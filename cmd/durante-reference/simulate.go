package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"strconv"

	"aonohako/internal/durante/reference"
)

const maxSimulationReport = 1 << 20

func simulate(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	flags := flag.NewFlagSet("simulate", flag.ContinueOnError)
	flags.SetOutput(stderr)
	path := flags.String("report", "-", "ordinary v15 or v15r1 work_measurement JSON object, up to 1 MiB (- for stdin)")
	lines := flags.Bool("jsonl", false, "read one report per line and emit each diagnostic estimate as JSON")
	var limitMS uint64
	flags.Func("limit-ms", "also compare with a positive CPU limit in milliseconds", func(value string) error {
		n, err := strconv.ParseUint(value, 10, 64)
		if err != nil || n == 0 {
			return fmt.Errorf("expected a positive decimal integer")
		}
		limitMS = n
		return nil
	})
	if err := flags.Parse(args); err != nil {
		return 1
	}
	if flags.NArg() != 0 || *path == "" {
		fmt.Fprintln(stderr, "usage: durante-reference simulate [-report path|-] [-jsonl] [-limit-ms ms]")
		return 1
	}
	if *path != "-" {
		file, err := os.Open(*path)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		defer file.Close()
		stdin = file
	}

	var decoder reference.V15Decoder
	out := json.NewEncoder(stdout)
	emit := func(raw []byte) error {
		if len(raw) > maxSimulationReport {
			return fmt.Errorf("work_measurement exceeds 1 MiB")
		}
		estimate, err := decoder.Simulate(raw, limitMS)
		if err != nil {
			return err
		}
		return out.Encode(estimate)
	}
	if !*lines {
		raw, err := io.ReadAll(io.LimitReader(stdin, maxSimulationReport+1))
		if err == nil {
			err = emit(raw)
		}
		if err != nil {
			fmt.Fprintln(stderr, "simulate:", err)
			return 1
		}
		return 0
	}

	scanner := bufio.NewScanner(stdin)
	scanner.Buffer(nil, maxSimulationReport+2) // Allow a full report followed by CRLF.
	line := 0
	for scanner.Scan() {
		line++
		if err := emit(scanner.Bytes()); err != nil {
			fmt.Fprintf(stderr, "simulate line %d: %v\n", line, err)
			return 1
		}
	}
	if err := scanner.Err(); err != nil {
		fmt.Fprintf(stderr, "simulate line %d: %v\n", line+1, err)
		return 1
	}
	if line == 0 {
		fmt.Fprintln(stderr, "empty JSONL input")
		return 1
	}
	return 0
}
