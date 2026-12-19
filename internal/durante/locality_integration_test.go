//go:build (durante_v15 || durante_v15r1) && linux && amd64

package durante

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

// Use the packaged v15 client and patched runtime. The serial loop alternates
// between entries 128 bytes apart through RCX. The two independent chains
// in the next loop each stay on one entry. The final loop reads two
// dependent words from one page and executes one divide on each pass.
func TestPackagedLocality(t *testing.T) {
	report := collectPackagedLocality(t, `
        .global _start
        .text
    _start:
        lea table(%rip), %rbx
        xor %ecx, %ecx
        mov $65536, %edx
    serial:
        mov (%rbx,%rcx,4), %ecx
        dec %edx
        jnz serial
        mov $1, %ecx
        mov $2, %r11d
        mov $65536, %edx
    parallel:
        mov (%rbx,%rcx,4), %ecx
        mov (%rbx,%r11,4), %r11d
        dec %edx
        jnz parallel
        mov $65536, %r8d
        mov $3, %edi
    ordinary:
        mov (%rbx), %eax
        mov (%rbx,%rax,4), %eax
        xor %edx, %edx
        div %edi
        dec %r8d
        jnz ordinary
        mov $60, %eax
        xor %edi, %edi
        syscall
        .section .rodata
    table:
        .long 32, 1, 2
        .zero 116
        .long 0
`, 11+13*65536)
	c, a := *report.Locality, *report.Activity
	if c.SerialPairs == 0 || c.SerialFar != c.SerialPairs || c.ParallelPairs == 0 || c.ParallelFar != 0 {
		t.Fatalf("incorrect chain counts: %+v", c)
	}
	// The entry sample has no address. The three loops each introduce
	// one branch history. Only the last loop reads an indirect word
	// and divides. Each chain's load recurrence takes five cycles.
	// Round once per sampled block. The entry has 6 instructions,
	// 1 read and no loop excess. The other (length, reads, excess)
	// triples are (3,1,17), (4,2,16) and (6,2,14). Both EAX and
	// EDX are reset before DIV. Independent divides are issued
	// once every five cycles. Only the first four instructions
	// of a sampled block contribute to the residual excess.
	const dividerExcess = 4*5 - 6
	const dividerPressure = (128*(1+2*2+dividerExcess) + 3) / 6
	residual := packagedResidualSamples(8+7*65536, 6)
	pressure := uint64(64) + 853*c.SerialPairs + 672*c.ParallelPairs + dividerPressure*a.Divides
	if a.Divides < 64 || a.Indirect != a.Divides || a.Regions != 1 ||
		a.Addresses != c.SerialPairs+c.ParallelPairs+a.Divides || a.Blocks != a.Addresses+1 ||
		a.BranchPairs+3 != a.Addresses || a.Changes != 0 || a.PressureX128 != pressure ||
		a.ExcessX4 != (5*4-3)*c.SerialPairs+(5*4-4)*c.ParallelPairs+dividerExcess*residual {
		t.Fatalf("incorrect block samples: %+v", a)
	}
}

// Only the first instruction of each three-instruction iteration is an
// indirect jump. Its destination is constant, so a sampled jump in v15r1
// adds three cycles of target latency. The original v15 adds none.
func TestPackagedLocalityIndirectDispatch(t *testing.T) {
	report := collectPackagedLocality(t, `
        .global _start
        .text
    _start:
        lea next(%rip), %rax
        mov $65536, %ecx
        jmp dispatch
    dispatch:
        jmp *%rax
    next:
        dec %ecx
        jne dispatch
        xor %edi, %edi
        mov $60, %eax
        syscall
`, 6+3*65536)
	var want uint64
	if EngineProfile == engineProfileV15R1 {
		want = 3 * 16 * packagedWindowSamples(3, 3, 1)
	}
	if a := report.Activity; a.Addresses != 0 || *a.LoadDelayX4 != want {
		t.Fatalf("unexpected dispatch on %s: addresses=%d, delay=%d, want delay=%d",
			EngineProfile, a.Addresses, *a.LoadDelayX4, want)
	}
}

// Only the copy reaches the next load. The subsequent AND depends on the
// loop index but its result is discarded. In the second loop, clearing DX
// leaves the upper half of EDX dependent on the preceding remainder.
func TestPackagedLocalityRegisterFlow(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        lea table(%rip), %rbx
        xor %ecx, %ecx
        mov $65536, %edx
        jmp chain
    chain:
        mov (%rbx,%rcx,4), %r10d
        COPY
        and %edx, %r10d
        dec %edx
        jnz chain
        mov $65536, %ecx
        mov $3, %r10d
        jmp divide
    divide:
        mov $21, %eax
        mov $0, %dx
        div %r10d
        sub $1, %ecx
        jnz divide
        mov $60, %eax
        xor %edi, %edi
        syscall
        .section .rodata
        .balign 4096
    table:
        .long 32
        .zero 124
        .long 0
`
	// A load takes five cycles and a dependent divide takes ten. Both
	// revisions rename one copy below three issue cycles. At exactly
	// 12 instructions (three cycles), v15 stops renaming and the MOV
	// adds one cycle to the load chain. v15r1 allows one rename per
	// full issue cycle, so the MOV adds no latency at this boundary.
	boundaryCycles := uint64(6)
	if EngineProfile == engineProfileV15R1 {
		boundaryCycles = 5
	}
	for _, tc := range []struct {
		name, copy     string
		length, cycles uint64
	}{
		{"rename", "mov %r10d, %ecx", 5, 5},
		{"two copies", "mov %r10d, %r11d\n        mov %r11d, %ecx", 6, 6},
		{"issue boundary", "mov %r10d, %ecx\n        .rept 7\n        nop\n        .endr", 12, boundaryCycles},
	} {
		t.Run(tc.name, func(t *testing.T) {
			report := collectPackagedLocality(t, strings.Replace(source, "COPY", tc.copy, 1), 10+(tc.length+5)*65536)
			c, a := *report.Locality, *report.Activity
			chain := packagedResidualSamples(4, tc.length)
			divide := packagedResidualSamples(7+tc.length*65536, 5)
			want := (tc.cycles*4-tc.length)*chain + (10*4-5)*divide
			if c.SerialPairs < 64 || c.SerialFar != c.SerialPairs || c.ParallelPairs != 0 ||
				a.Divides < 64 || a.Addresses < c.SerialPairs || a.ExcessX4 != want {
				t.Fatalf("incorrect register dependencies (want excess %d): %+v, %+v", want, c, a)
			}
		})
	}
}

// MOVZX only consumes the byte just defined by SETcc. The other bits of
// the preceding remainder are dead before the following DIV reads EDX.
func TestPackagedLocalityByteRead(t *testing.T) {
	report := collectPackagedLocality(t, `
        .global _start
        .text
    _start:
        mov $65536, %ecx
        mov $3, %r10d
        xor %edx, %edx
        jmp again
    again:
        test %ecx, %ecx
        setz %dl
        movzbl %dl, %edx
        mov $21, %eax
        div %r10d
        sub $1, %ecx
        jnz again
        mov $60, %eax
        xor %edi, %edi
        syscall
`, 7+7*65536)
	a := *report.Activity
	if a.Divides < 64 || a.ExcessX4 != (4*5-7)*packagedResidualSamples(4, 7) {
		t.Fatalf("false dependency on the previous remainder: %+v", a)
	}
}

// All three reads use one record. Only a nonzero stride through half a
// cache line qualifies. Keep the instruction count and quotient fixed.
func TestPackagedLocalityDivideOverlap(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        lea table(%rip), %rsi
        lea table+16(%rip), %rdi
        mov $3, %r10d
        mov $65536, %ecx
        jmp again
    again:
        mov (%rsi), %eax
        add 4(%rsi), %eax
        add 8(%rsi), %eax
        add $21, %eax
        xor %edx, %edx
        div %r10d
        add $STEP, %rsi
        add $4, %rdi
        dec %ecx
        jnz again
        cmp $7, %eax
        setne %dil
        movzbl %dil, %edi
        mov $60, %eax
        syscall
        .bss
        .balign 4096
    table:
        .skip 65536*33+12
`
	// Offsets 0..7 count a divide. The first loop sample (target 4096,
	// offset 1) has no preceding stride observation to confirm overlap.
	divides := packagedWindowSamples(5, 10, 8)
	for _, tc := range []struct {
		step    string
		overlap uint64
	}{{"12", divides - 1}, {"32", divides - 1}, {"33", 0}, {"0", 0}} {
		a := collectPackagedLocality(t, strings.Replace(source, "STEP", tc.step, 1), 5+10*65536+5).Activity
		if divides < 64 || a.Divides != divides || *a.OverlappedDivides != tc.overlap || a.ExcessX4 == 0 {
			t.Fatalf("stride %s: got %d of %d overlapping divides (excess %d), want %d of %d",
				tc.step, *a.OverlappedDivides, a.Divides, a.ExcessX4, tc.overlap, divides)
		}
	}
}

// The comparison's address only exists on exit. The conditional block
// contains four instructions and its tail contains two. The same 67
// samples see the comparison in both runs. Between them the index
// advances by 597 to 2747 iterations, so only the wide walk exceeds
// 32 KiB at every observation.
func TestPackagedLocalityExitAddress(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        lea table(%rip), %rbx
        xor %edx, %edx
        mov $65536, %ecx
        jmp again
    again:
        add $STEP, %edx
        lea (%rbx,%rdx), %r10
        cmpl $0, (%r10)
        jne fail
        dec %ecx
        jnz again
        mov $60, %eax
        xor %edi, %edi
        syscall
    fail:
        ud2
        .bss
        .balign 4096
    table:
        .skip 8388612
`
	sample := func(step string) Activity {
		return *collectPackagedLocality(t, strings.ReplaceAll(source, "STEP", step), 7+6*65536).Activity
	}
	near, far := sample("4"), sample("128")
	hits := packagedResidualSamples(4, 6)
	// Two successive long moves raise each eligible sample from 96
	// to the existing cap. No other counter can change.
	if hits != 67 || near.Addresses != 0 || far.PressureX128 != near.PressureX128+(hits-2)*(2048-96) {
		t.Fatalf("wrong successor cost for %d samples: near=%+v far=%+v", hits, near, far)
	}
	far.PressureX128 = near.PressureX128
	if !reflect.DeepEqual(far, near) {
		t.Fatalf("unexpected counter change: near=%+v far=%+v", near, far)
	}
}

// Two links 512 KiB apart revisit the same pages. With matching fields
// each cold page contributes 16*16/4 once for the four-instruction block.
func TestPackagedLocalityLoadDelay(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        lea nodes(%rip), %rbx
        lea nodes+524288(%rip), %rdx
        mov %rdx, 8(%rbx)
        mov %rbx, FIELD(%rdx)
        mov $65536, %ecx
        jmp again
    again:
        mov 8(%rbx), %rdi
        mov FIELD(%rdi), %rax
        mov %rax, (%rbx)
        call leaf
        dec %ecx
        jne again
        cmp %rbx, (%rbx)
        setne %dil
        movzbl %dil, %edi
        mov $60, %eax
        syscall
    leaf:
        ret
        .bss
        .balign 4096
    nodes:
        .skip 524288+24
`
	reads := packagedResidualSamples(6, 7)
	for _, tc := range []struct {
		field string
		delay uint64
	}{{"8", 128}, {"16", 0}} {
		a := collectPackagedLocality(t, strings.ReplaceAll(source, "FIELD", tc.field), 6+7*65536+5).Activity
		if reads < 2 || a.Addresses != reads || a.Indirect != reads || a.Regions != 1 || *a.LoadDelayX4 != tc.delay {
			t.Fatalf("field +%s: expected %d samples and delay %d, got %+v, delay %d", tc.field, reads, tc.delay, a, *a.LoadDelayX4)
		}
	}
}

// Both nodes point to the other page. The fourth sampled serial pair
// confirms the short cycle. Two independent chains visit the same pages
// in opposite phases and must never count as bounded serial hops.
func TestPackagedLocalityBoundedHops(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        lea nodes(%rip), %rbx
        lea nodes+4096(%rip), %rdx
        mov %rdx, (%rbx)
        mov %rbx, (%rdx)
        mov $65536, %ecx
        jmp again
    again:
        mov (%rbx), %rbx
        SECOND
        dec %ecx
        jne again
        cmp %rdx, (%rbx)
        setne %dil
        movzbl %dil, %edi
        mov $60, %eax
        syscall
        .bss
        .balign 4096
    nodes:
        .skip 4096+8
`
	pairs := packagedResidualSamples(6, 4)
	for _, tc := range []struct {
		second                 string
		serial, parallel, hops uint64
	}{
		{"nop", pairs, 0, pairs - 3},
		{"mov (%rdx), %rdx", 0, pairs, 0},
	} {
		report := collectPackagedLocality(t, strings.Replace(source, "SECOND", tc.second, 1), 6+4*65536+5)
		c, a := report.Locality, report.Activity
		if pairs < 4 || c.SerialPairs != tc.serial || c.SerialFar != tc.serial || c.ParallelPairs != tc.parallel ||
			*a.BoundedHops != tc.hops || *a.LoadDelayX4 != 0 {
			t.Fatalf("%s: got %+v, %d bounded hops and delay %d, want %d hops", tc.second, c, *a.BoundedHops, *a.LoadDelayX4, tc.hops)
		}
	}
}

// Repeating a key creates feedback only when the load and store use
// the same table. Alternating keys break that dependency on every step.
func TestPackagedLocalityIndexedUpdate(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        lea keys(%rip), %rsi
        mov $65536, %ecx
        lea counters+OFFSET(%rip), %r10
        lea counters(%rip), %r11
        jmp again
    again:
        mov (%rsi), %eax
        mov (%r10,%rax,4), %edx
        inc %edx
        mov %edx, (%r11,%rax,4)
        add $4, %rsi
        dec %ecx
        jnz again
        cmpl $EXPECTED, (%r11)
        setne %dil
        movzbl %dil, %edi
        mov $60, %eax
        syscall
        .bss
        .balign 4096
    counters:
        .skip 128
        .section .rodata
        .balign 4096
    keys:
        .rept 32768
        .long 0, SECOND
        .endr
`
	samples := packagedWindowSamples(5, 7, 7)
	// One five-instruction entry and two reads per loop sample. The
	// sixth consecutive match starts charging the six-cycle residual.
	const entry = (128 + 2) / 5
	const loop = (128*(1+2*2) + 3) / 7
	const residual = (128*(4*6-7) + 3) / 7
	for _, tc := range []struct {
		offset, second, expected string
		charged                  uint64
	}{
		{"0", "0", "65536", samples - 5},
		{"64", "0", "1", 0},
		{"0", "1", "32768", 0},
	} {
		asm := strings.NewReplacer("OFFSET", tc.offset, "SECOND", tc.second, "EXPECTED", tc.expected).Replace(source)
		a := collectPackagedLocality(t, asm, 5+7*65536+5).Activity
		want := entry + samples*loop + tc.charged*residual
		if samples < 6 || a.Blocks != samples+1 || a.Addresses != samples || a.Indirect != samples ||
			a.ExcessX4 != 0 || a.PressureX128 != want {
			t.Fatalf("offset %s second key %s: got %+v, want %d loop samples and pressure %d",
				tc.offset, tc.second, a, samples, want)
		}
	}
}

func packagedResidualSamples(prefix, instructions uint64) uint64 {
	return packagedWindowSamples(prefix, instructions, 4)
}

// All loops above run 65536 times, with no block spanning two targets.
// The entry target (zero) is before every loop in these fixtures.
func packagedWindowSamples(prefix, instructions, window uint64) uint64 {
	var count uint64
	state := uint32(1)
	for target := uint64(4096); target < prefix+65536*instructions; {
		if target >= prefix && (target-prefix)%instructions < window {
			count++
		}
		state ^= state << 13
		state ^= state >> 17
		state ^= state << 5
		target += 3584 + uint64(state>>22)
	}
	return count
}

// Both loops together execute ten iterations per pair. A fixed split (4,6)
// changes sampled successors too, but only the alternating (4,6)/(6,4)
// split changes the trip counts in step with the intervening loop.
func TestPackagedLocalityPeriodicChanges(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        mov $65536, %r8d
        mov $4, %r9d
        xor %edi, %edi
    pair:
        mov %r9d, %ecx
        test %ecx, %ecx
        jz fail
    first:
        add %ecx, %edi
        xor %ecx, %edi
        dec %ecx
        jnz first
        mov $10, %edx
        sub %r9d, %edx
        jz fail
    second:
        add %edx, %edi
        xor %edx, %edi
        dec %edx
        jnz second
        xor $TOGGLE, %r9d
        dec %r8d
        jnz pair
        xor %edi, %edi
        mov $60, %eax
        syscall
    fail:
        ud2
`
	for _, toggle := range []string{"0", "2"} {
		report := collectPackagedLocality(t, strings.Replace(source, "TOGGLE", toggle, 1), 6+(3+4*10+3+3)*65536)
		a := report.Activity
		if a.Changes == 0 || (*a.PeriodicChanges != 0) != (toggle == "2") {
			t.Fatalf("toggle=%s: %d periodic changes among %d successor changes", toggle, *a.PeriodicChanges, a.Changes)
		}
	}
}

// Sweep twice the 4096-page writer capacity several times. Both loops
// store at the same addresses. Only the one without a read can evict.
func TestPackagedLocalityWriteEvictions(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        mov $4, %r8d
    pass:
        lea table(%rip), %rsi
        mov $2097152, %ecx
        jmp again
    again:
        READ
        mov %ecx, (%rsi)
        add $16, %rsi
        dec %ecx
        jnz again
        dec %r8d
        jnz pass
        xor %edi, %edi
        mov $60, %eax
        syscall
        .bss
        .balign 4096
    table:
        .skip 33554432
`
	for _, read := range []string{"nop", "mov (%rsi), %eax"} {
		a := collectPackagedLocality(t, strings.Replace(source, "READ", read, 1), 4+4*(5+5*2097152)).Activity
		if (*a.WriteEvictions > 0) != (read == "nop") || (a.Addresses > 0) != (read != "nop") {
			t.Fatalf("%s: got %d evictions and %d read samples", read, *a.WriteEvictions, a.Addresses)
		}
	}
}

// Four passes write the same number of words at a 32-byte stride.
// Only the buffer offsets change. All four buffers fit in the page table.
func TestPackagedLocalityStoreSweep(t *testing.T) {
	const source = `
        .global _start
        .text
    _start:
        .set size, 4*1024*1024
        .set offset, 0
        .rept 4
        lea table+offset(%rip), %rsi
        mov $(size/32), %ecx
        jmp 1f
    1:
        movl $0, (%rsi)
        add $32, %rsi
        dec %ecx
        jnz 1b
        .set offset, (offset+size) % (BUFFERS*size)
        .endr
        xor %edi, %edi
        mov $60, %eax
        syscall
        .bss
        .balign 4096
    table:
        .skip 4*size
`
	const rounds = (4 << 20) / 32
	const instructions = 4*(3+4*rounds) + 3
	var previous uint64
	for _, buffers := range []string{"1", "2", "4"} {
		a := collectPackagedLocality(t, strings.Replace(source, "BUFFERS", buffers, 1), instructions).Activity
		if a.Addresses != 0 || *a.WriteEvictions != 0 || *a.LoadDelayX4 <= previous {
			t.Fatalf("%s buffers: got %d reads, %d evictions and delay %d, want delay above %d",
				buffers, a.Addresses, *a.WriteEvictions, *a.LoadDelayX4, previous)
		}
		previous = *a.LoadDelayX4
	}
}

// Sweep disjoint source and destination regions. A fixed pointer on
// the other side of MOVS must not mask the active side's movement.
func TestPackagedLocalityREP(t *testing.T) {
	report := collectPackagedLocality(t, `
        .global _start
        .text
    _start:
        cld
        lea source(%rip), %rsi
        lea target(%rip), %rdi
        mov $8, %ecx
        rep movsb
        lea source+1048576(%rip), %rsi
        lea target(%rip), %rdi
        mov $3, %ecx
        rep movsq
        lea source(%rip), %rsi
        lea target+16777216(%rip), %rdi
        mov $13, %ecx
        rep movsb
        lea target(%rip), %rdi
        mov $1, %eax
        mov $7, %ecx
        rep stosb
        lea target+16777216(%rip), %rdi
        mov $2, %ecx
        rep stosq
        xor %edi, %edi
        mov $60, %eax
        syscall
        .bss
    source: .skip 1048640
    target: .skip 16777280
`, 23)
	wantREP := REPBreakdown{Version: 1, MOVSBytes: 45, STOSBytes: 23, MOVSEntries: 3, STOSEntries: 2}
	want := REPLocality{Version: 1, MOVSWideBytes: 37, MOVSStreamBytes: 13, STOSWideBytes: 16, STOSStreamBytes: 16}
	if report.REPBytes == nil || *report.REPBytes != 68 || report.REPBreakdown == nil || *report.REPBreakdown != wantREP ||
		*report.REPLocality != want {
		t.Fatalf("incorrect REP samples: %+v, %+v, %+v", report, report.REPBreakdown, report.REPLocality)
	}
}

// At a fixed address the first request covers the entire span only
// when its size strictly exceeds the threshold. A zero count still
// contributes one entry. Compare the plain and live counters on the wire.
func TestPackagedLocalityREPThresholds(t *testing.T) {
	const wide, stream = 1 << 20, 16 << 20
	for _, sample := range []struct {
		size, wideBytes, streamBytes uint64
	}{
		{0, 0, 0},
		{wide, 0, 0},
		{wide + 1, wide + 1, 0},
		{stream, stream, 0},
		{stream + 1, stream + 1, stream + 1},
	} {
		t.Run(fmt.Sprint(sample.size), func(t *testing.T) {
			assembly := fmt.Sprintf(`
        .global _start
        .text
    _start:
        cld
        lea source(%%rip), %%rsi
        lea target(%%rip), %%rdi
        mov $%[1]d, %%ecx
        rep movsb
        lea target(%%rip), %%rdi
        xor %%eax, %%eax
        mov $%[1]d, %%ecx
        rep stosb
        xor %%edi, %%edi
        mov $60, %%eax
        syscall
        .bss
    source: .skip %[2]d
    target: .skip %[2]d
`, sample.size, max(1, sample.size))
			report := collectPackagedLocality(t, assembly, 12)
			ops := REPBreakdown{Version: 1, MOVSBytes: sample.size, STOSBytes: sample.size, MOVSEntries: 1, STOSEntries: 1}
			spans := REPLocality{Version: 1, MOVSWideBytes: sample.wideBytes, MOVSStreamBytes: sample.streamBytes,
				STOSWideBytes: sample.wideBytes, STOSStreamBytes: sample.streamBytes}
			if report.REPBreakdown == nil || *report.REPBreakdown != ops || *report.REPLocality != spans {
				t.Fatalf("incorrect first REP spans: %+v, %+v", report.REPBreakdown, report.REPLocality)
			}
		})
	}
}

func collectPackagedLocality(t *testing.T, assembly string, instructions uint64) Report {
	t.Helper()
	key := "AONOHAKO_TEST_DURANTE_V15"
	if EngineProfile == engineProfileV15R1 {
		key = "AONOHAKO_TEST_DURANTE_V15R1"
	}
	installation := os.Getenv(key)
	if installation == "" {
		t.Skipf("set %s to the %s installation directory", key, EngineProfile)
	}
	root := t.TempDir()
	binary := filepath.Join(root, "chains")
	ctx, cancel := context.WithTimeout(t.Context(), time.Minute)
	defer cancel()
	build := exec.CommandContext(ctx, "cc", "-static", "-nostdlib", "-no-pie", "-x", "assembler", "-", "-o", binary)
	build.Stdin = strings.NewReader(assembly)
	if out, err := build.CombinedOutput(); err != nil {
		t.Fatalf("build chains: %v, %s", err, out)
	}
	cfg, err := ParseConfig("cpp", filepath.Join(installation, "dynamorio/bin64/drrun"),
		filepath.Join(installation, "lib/libdurante.so"), DispatchDefault)
	if err != nil {
		t.Fatal(err)
	}
	var first Report
	for _, live := range []bool{false, true} {
		session, err := Prepare(ctx, root, cfg, "CPP20", os.Geteuid(), os.Getegid())
		if err != nil {
			t.Fatal(err)
		}
		argv, env, err := session.Runtime("CPP20", []string{binary}, os.Environ())
		if err != nil {
			t.Fatal(err)
		}
		var clock *WorkClock
		var path string
		if live {
			clock, err = OpenWorkClock(root, os.Getegid())
			if err != nil {
				t.Fatal(err)
			}
			defer clock.Close()
			path = clock.Path()
		}
		argv = session.WrapWithWorkClock(argv, path, nil)
		run := exec.CommandContext(ctx, argv[0], argv[1:]...)
		run.Env = env
		if out, err := run.CombinedOutput(); err != nil {
			t.Fatalf("execute chains: %v, %s", err, out)
		}
		report := session.Collect(run.Process.Pid)
		if !report.Complete || !report.ValidInstallationIdentity() || !report.ValidSampleCounters() ||
			report.Locality == nil || report.Activity == nil || report.Activity.Version != 2 ||
			report.Activity.PeriodicChanges == nil || report.Activity.WriteEvictions == nil || report.Activity.LoadDelayX4 == nil ||
			report.Activity.OverlappedDivides == nil || *report.Activity.OverlappedDivides > report.Activity.Divides ||
			report.Activity.BoundedHops == nil || report.Activity.Blocks == 0 || report.REPLocality == nil ||
			report.Instructions == nil || *report.Instructions != instructions {
			t.Fatalf("unexpected packaged report: %+v", report)
		}
		wire, err := json.Marshal(report)
		var decoded Report
		if err != nil || json.Unmarshal(wire, &decoded) != nil || decoded.Locality == nil ||
			*decoded.Locality != *report.Locality || !reflect.DeepEqual(decoded.Activity, report.Activity) ||
			!reflect.DeepEqual(decoded.REPLocality, report.REPLocality) {
			t.Fatalf("wire report lost counts: %s, %v", wire, err)
		}
		if !live {
			first = *report
		} else if p := clock.Snapshot(); p == nil || !p.Matches(report) || *report.Locality != *first.Locality ||
			!reflect.DeepEqual(report.Activity, first.Activity) || *report.REPLocality != *first.REPLocality ||
			!reflect.DeepEqual(report.REPBreakdown, first.REPBreakdown) {
			t.Fatalf("live and terminal disagree: progress=%+v locality=%+v/%+v activity=%+v/%+v REP locality=%+v/%+v",
				p, first.Locality, report.Locality, first.Activity, report.Activity, first.REPLocality, report.REPLocality)
		}
	}
	return first
}
