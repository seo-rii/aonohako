// Regenerates golden.json from the browser side of the contract.
//
// Each case is compiled the way a browser does it: wasm-idle's own
// gccCompilePlan produces the stages and the bundle's WebAssembly cc1/cc1plus,
// as and ld run them. The recorded SHA-256 is what aonohako's twin toolchain
// must reproduce byte for byte.
//
//   node --experimental-strip-types internal/gccbundletest/generate.mjs \
//     --bundle <extracted gcc bundle directory> --wasm-idle <wasm-idle checkout> \
//     --revision <wasm-idle commit> [--check]
//
// --check verifies golden.json instead of rewriting it.
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const options = {};
for (let i = 2; i < process.argv.length; i++) {
	const name = process.argv[i];
	if (name === '--check') options.check = true;
	else if (['--bundle', '--wasm-idle', '--revision'].includes(name)) options[name.slice(2)] = process.argv[++i];
	else throw new Error(`unknown option: ${name}`);
}
if (!options.bundle || !options['wasm-idle']) throw new Error('--bundle and --wasm-idle are required');
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

const { gccCompilePlan } = await import(
	pathToFileURL(path.join(options['wasm-idle'], 'packages/gcc/src/plan.ts')).href
);
const manifestBytes = fs.readFileSync(path.join(options.bundle, 'gcc-toolchain.v1.json'));
const manifest = JSON.parse(manifestBytes);
const goldenPath = path.join(here, 'golden.json');
const golden = JSON.parse(fs.readFileSync(goldenPath, 'utf8'));
if (sha256(manifestBytes) !== golden.manifestSha256 && options.check)
	throw new Error('bundle manifest does not match golden.json');

// The bundle's sysroot is a plain ustar archive of regular files and directories.
const tar = fs.readFileSync(path.join(options.bundle, manifest.assets.sysroot.path));
if (sha256(tar) !== manifest.assets.sysroot.sha256) throw new Error('sysroot does not match the manifest');
const sysroot = new Map();
const directories = [];
const text = (start, length) => {
	const field = tar.subarray(start, start + length);
	const end = field.indexOf(0);
	return field.subarray(0, end < 0 ? length : end).toString('utf8');
};
for (let offset = 0; offset + 512 <= tar.length; ) {
	if (tar.subarray(offset, offset + 512).every((byte) => byte === 0)) break;
	const prefix = text(offset + 345, 155);
	const name = ((prefix ? `${prefix}/` : '') + text(offset, 100)).replace(/^\.\//, '').replace(/\/$/, '');
	const size = Number.parseInt(text(offset + 124, 12).trim() || '0', 8);
	const type = String.fromCharCode(tar[offset + 156] || 48);
	if (type === '5') {
		if (name) directories.push(`/sysroot/${name}`);
	} else if (type === '0') sysroot.set(`/sysroot/${name}`, tar.subarray(offset + 512, offset + 512 + size));
	else throw new Error(`unsupported sysroot entry type ${type}: ${name}`);
	offset += 512 + Math.ceil(size / 512) * 512;
}

const modules = {};
async function runStage(stage, workspace) {
	modules[stage.tool] ??= {
		factory: (await import(pathToFileURL(path.join(options.bundle, manifest.assets[`${stage.tool}Js`].path)).href)).default,
		wasm: new WebAssembly.Module(fs.readFileSync(path.join(options.bundle, manifest.assets[`${stage.tool}Wasm`].path)))
	};
	const diagnostics = [];
	const module = await modules[stage.tool].factory({
		noInitialRun: true,
		instantiateWasm(imports, receive) {
			const instance = new WebAssembly.Instance(modules[stage.tool].wasm, imports);
			receive(instance, modules[stage.tool].wasm);
			return instance.exports;
		},
		print: (line) => diagnostics.push(line),
		printErr: (line) => diagnostics.push(line)
	});
	const write = (file, bytes) => {
		module.FS.mkdirTree(path.posix.dirname(file));
		module.FS.writeFile(file, bytes);
	};
	for (const dir of ['/workspace', '/tmp', '/sysroot', ...directories]) module.FS.mkdirTree(dir);
	for (const [file, bytes] of sysroot) write(file, bytes);
	for (const [file, bytes] of workspace) {
		if (file.startsWith('/tmp/')) {
			// Same visibility as the browser Worker: the assembler also sees
			// earlier outputs in the workspace, other tools only their inputs.
			if (stage.tool === 'as') write('/workspace/' + file.slice('/tmp/'.length), bytes);
			if (!stage.argv.includes(file)) continue;
		}
		write(file, bytes);
	}
	module.FS.chdir('/workspace');
	let code = 0;
	try {
		const returned = module.callMain([...stage.argv]);
		if (Number.isInteger(returned)) code = returned;
	} catch (error) {
		if (error?.name !== 'ExitStatus') throw error;
		code = error.status;
	}
	if (code !== 0) throw new Error(`${stage.tool} exited with ${code}:\n${diagnostics.join('\n')}`);
	workspace.set(stage.output, Uint8Array.from(module.FS.readFile(stage.output)));
}

let mismatch = false;
for (const entry of golden.cases) {
	const unit = /\.(c|cpp|cc|cxx)$/i;
	const primary = entry.entryPoint ?? entry.sources.find((source) => unit.test(source));
	const read = (source) => fs.readFileSync(path.join(here, 'cases', entry.name, source));
	const others = entry.sources.filter((source) => source !== primary);
	const plan = gccCompilePlan(
		{
			code: read(primary).toString('utf8'),
			language: entry.standard.includes('++') ? 'cpp' : 'c',
			standard: entry.standard,
			defines: ['ONLINE_JUDGE=1'],
			...(others.length
				? {
						files: others.map((source) => ({ path: source, contents: new Uint8Array(read(source)) })),
						sources: others.filter((source) => unit.test(source))
					}
				: {})
		},
		manifest,
		sysroot
	);
	const workspace = new Map(plan.files.map((file) => [file.path, file.contents]));
	for (const stage of plan.stages) await runStage(stage, workspace);
	const elf = workspace.get('/tmp/program.elf');
	const result = { elfSha256: sha256(elf), elfBytes: elf.length };
	if (options.check && (result.elfSha256 !== entry.elfSha256 || result.elfBytes !== entry.elfBytes)) {
		mismatch = true;
		console.error(`${entry.name}: golden ${entry.elfSha256} (${entry.elfBytes} bytes), bundle ${result.elfSha256} (${result.elfBytes} bytes)`);
	} else console.error(`${entry.name}: ${result.elfSha256} (${result.elfBytes} bytes)`);
	Object.assign(entry, result);
}
if (options.check) process.exit(mismatch ? 1 : 0);
golden.manifestSha256 = sha256(manifestBytes);
if (options.revision) golden.wasmIdleRevision = options.revision;
fs.writeFileSync(goldenPath, JSON.stringify(golden, null, '\t') + '\n');
