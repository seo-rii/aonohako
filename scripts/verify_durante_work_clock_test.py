"""Verify when the v15 work-clock fixture may expose terminal samples."""
import unittest

from verify_durante_work_clock import V15_PROFILE, check_v15_samples


def completed():
    return dict(engine_profile=V15_PROFILE, complete=True,
                rep_breakdown=dict(version=1, movs_bytes=10, stos_bytes=9),
                rep_locality=dict(version=1, movs_wide_bytes=10, movs_stream_bytes=3,
                                  stos_wide_bytes=8, stos_stream_bytes=7),
                locality=dict(version=1, serial_pairs=0, serial_far=0, parallel_pairs=2, parallel_far=1),
                activity=dict(version=1, blocks=2, branch_pairs=1, changes=1, divides=6, indirect=5,
                              excess_x4=254, addresses=1, regions=0, pressure_x128=4096))


def check(report, *, state="complete", source="natural", progress=None, latency=False, profile=V15_PROFILE):
    execution = dict(state=state, termination_source=source, clock=dict(progress=progress or {}))
    check_v15_samples(dict(work_measurement=report, work_measurement_execution=execution), latency, "test", profile)


class Samples(unittest.TestCase):
    def test_revision_must_match_initial_measurement(self):
        revised = "dynamorio-11.3-durante-v15r1-vm32m"
        report = completed() | {"engine_profile": revised}
        report["activity"].update(version=2, periodic_changes=0, write_evictions=0,
                                  load_delay_x4=4096, overlapped_divides=0, bounded_hops=0)
        check(report, profile=revised)
        check(dict(engine_profile=revised, complete=False), state="budget_exceeded", source="watchdog",
              profile=revised)
        with self.assertRaises(RuntimeError):
            check(report)
        with self.assertRaises(RuntimeError):
            check(completed(), profile=revised)
        older = "dynamorio-11.3-durante-v14r1-vm32m"
        with self.assertRaises(RuntimeError):
            check(report | {"engine_profile": older}, profile=older)

    def test_complete_including_exit_time_crossing(self):
        check(completed())
        check(completed(), state="budget_exceeded", source="durante_work_clock_final")
        for group in ("locality", "activity", "rep_locality"):
            report = completed()
            del report[group]
            with self.assertRaises(RuntimeError):
                check(report)
            with self.assertRaises(RuntimeError):
                check(completed(), progress={group: {}})
        for invalid in ({"version": True}, {"blocks": -1}, {"addresses": 1 << 64}, {"unknown": 0},
                        {"changes": 2}, {"branch_pairs": 3}, {"regions": 2}, {"divides": 7},
                        {"indirect": 7}, {"excess_x4": 255}, {"pressure_x128": 4097},
                        {"pressure_x128": None}, {"pressure_x128": False}):
            with self.subTest(change=invalid), self.assertRaises(RuntimeError):
                report = completed()
                report["activity"].update(invalid)
                check(report)
        with self.assertRaises(RuntimeError):
            report = completed()
            report["locality"]["serial_far"] = 1
            check(report)

    def test_activity_v2_requires_bounded_counts(self):
        report = completed()
        activity = report["activity"]
        activity["version"] = 2
        with self.assertRaises(RuntimeError):
            check(report)
        for count in (0, 1):
            activity["periodic_changes"] = count
            activity["write_evictions"] = count
            activity["load_delay_x4"] = 4096 * count
            activity["overlapped_divides"] = activity["divides"] * count
            activity["bounded_hops"] = 0
            check(report)
            check(report, state="budget_exceeded", source="durante_work_clock_final")
        for key, value in (("version", 1), ("version", 3), ("version", 2.0), ("changes", 0),
                           ("write_evictions", 2), ("write_evictions", -1), ("write_evictions", None),
                           ("write_evictions", False), ("write_evictions", 1.0), ("write_evictions", 1 << 64),
                           ("load_delay_x4", 4097), ("load_delay_x4", -1), ("load_delay_x4", None),
                           ("load_delay_x4", False), ("load_delay_x4", 1.0), ("load_delay_x4", 1 << 64),
                           ("overlapped_divides", 7), ("overlapped_divides", -1), ("overlapped_divides", None),
                           ("overlapped_divides", False), ("overlapped_divides", 1.0), ("overlapped_divides", 1 << 64),
                           ("bounded_hops", 1), ("bounded_hops", -1), ("bounded_hops", None),
                           ("bounded_hops", False), ("bounded_hops", 0.0), ("bounded_hops", 1 << 64),
                           ("periodic_changes", 2), ("periodic_changes", -1), ("periodic_changes", None),
                           ("periodic_changes", False), ("periodic_changes", 1.0), ("periodic_changes", 1 << 64)):
            with self.subTest(key=key, value=value), self.assertRaises(RuntimeError):
                check(report | {"activity": activity | {key: value}})
        for field in activity:
            with self.subTest(missing=field), self.assertRaises(RuntimeError):
                check(report | {"activity": {k: v for k, v in activity.items() if k != field}})
        for field in ("periodic_changes", "write_evictions", "load_delay_x4", "overlapped_divides", "bounded_hops"):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                legacy = completed()
                legacy["activity"][field] = 0
                check(legacy)

    def test_load_delay_full_unsigned_range(self):
        report = completed()
        activity = report["activity"]
        activity.update(version=2, periodic_changes=0, write_evictions=0, blocks=1 << 53,
                        load_delay_x4=(1 << 64) - 1, overlapped_divides=0, bounded_hops=0)
        check(report)
        activity["blocks"] -= 1
        with self.assertRaises(RuntimeError):
            check(report)
        activity["load_delay_x4"] = 2048 * activity["blocks"]
        check(report)

    def test_overlapped_divides_including_zero_and_uint64_limit(self):
        for divides in (0, (1 << 64) - 2):
            report = completed()
            report["activity"].update(version=2, blocks=(1 << 64) - 1, periodic_changes=0, write_evictions=0,
                                      load_delay_x4=0, divides=divides, overlapped_divides=divides, bounded_hops=0)
            check(report)
            report["activity"]["overlapped_divides"] += 1
            with self.assertRaises(RuntimeError):
                check(report)
            report["activity"]["divides"] += 1
            check(report)

    def test_bounded_hops_fit_both_serial_far_and_blocks(self):
        report = completed()
        report["locality"].update(serial_pairs=3, serial_far=2, parallel_pairs=0, parallel_far=0)
        report["activity"].update(version=2, blocks=3, periodic_changes=0, write_evictions=0,
                                  load_delay_x4=0, overlapped_divides=0, bounded_hops=2)
        check(report, state="budget_exceeded", source="durante_work_clock_final")
        report["activity"]["bounded_hops"] = 3
        with self.assertRaises(RuntimeError):
            check(report)
        report["locality"]["serial_far"] = 3
        check(report)
        report["activity"]["blocks"] = 2
        with self.assertRaises(RuntimeError):
            check(report)

    def test_rep_bytes_are_nested(self):
        for op in ("movs", "stos"):
            for name in ("_wide_bytes", "_stream_bytes"):
                with self.subTest(operation=op, name=name), self.assertRaises(RuntimeError):
                    report = completed()
                    report["rep_locality"][op + name] = 11
                    check(report)
            with self.assertRaises(RuntimeError):
                report = completed()
                del report["rep_breakdown"][op + "_bytes"]
                check(report)

    def test_pressure_is_required_even_when_zero(self):
        report = completed()
        report["activity"]["pressure_x128"] = 0
        check(report)
        del report["activity"]["pressure_x128"]
        with self.assertRaises(RuntimeError):
            check(report)

    def test_no_terminal_samples_on_interruption(self):
        report = dict(engine_profile=V15_PROFILE, complete=False)
        for state in ("budget_exceeded", "resource_exhausted"):
            check(report, state=state, source="watchdog")
            for field in ("instructions", "rep_bytes", "locality", "activity", "rep_locality"):
                with self.subTest(state=state, field=field), self.assertRaises(RuntimeError):
                    check(report | {field: 0}, state=state, source="watchdog")

    def test_latency_and_ordinary_are_disjoint(self):
        check(dict(engine_profile=V15_PROFILE, complete=True, latency_bound={}), latency=True)
        with self.assertRaises(RuntimeError):
            check(completed(), latency=True)
        with self.assertRaises(RuntimeError):
            check(completed() | {"latency_bound": {}})

    def test_protected_streams_cannot_be_worker_results(self):
        for key in ("meter_protection", "Meter_Protection", "meter_protection_requested",
                    "meter_protection_version", "vector", "Vector"):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                check(completed() | {key: None})
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                check(completed(), progress={key: None})


if __name__ == "__main__":
    unittest.main()
