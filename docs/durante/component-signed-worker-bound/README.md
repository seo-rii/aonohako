# Can extrapolation between ordinary Cloud Run workers recover Milan CPU time?

On the mixed 100 submissions, the best fixed affine combination of the five workers' user and system CPU times has a worst relative error of **39.77%**. Giving each submission the most favorable reference time anywhere between its fastest and slowest pinned GCE run still leaves **39.42%**. Coefficients may be negative, and the fit may use all the correct answers. This closes the possibility that subtracting one worker's time from another, or adding a shared offset, could bring all 100 observed submissions within ±30%. [Exact certificates](results.json)

| Signals available on the five ordinary Cloud workers | 40 native, median | 40 native, favorable range | All 100, median | All 100, favorable range |
|---|---:|---:|---:|---:|
| Total CPU per worker | 40.79% | 40.68% | 46.67% | 45.68% |
| Total CPU per worker and a shared offset | 40.48% | 40.35% | 41.10% | 40.44% |
| User and system CPU per worker and a shared offset | 37.39% | 36.99% | 39.77% | 39.42% |

Each entry is the smallest attainable maximum absolute relative error in its column. The native cohort contains 20 C++ and 20 Rust inputs. The full cohort adds 15 each from Java, Erlang, PyPy and Node.js. Each Cloud coordinate is the median of three launches of the exact request on that particular worker. The split model takes the median of target user CPU and target system CPU separately. Every GCE reference has seven ordinary CPU1-pinned Milan measurements. The source study verified all 1,500 Cloud and 700 GCE outputs. The earlier nonnegative-price bound used the same workers. [Original experiment and signed errors](../component-long-mixed100/) · [Nonnegative-price analysis](../component-long-mixed100/bound_results.json)

## Verification

For an allowable worst relative error `e`, the predicted time must be at most `(1+e) × high` and at least `(1−e) × low`. Set both endpoints to the median for the primary comparison. For the favorable-range comparison use the smallest and largest of the seven observed ordinary times. For each cohort and model, the verifier reconstructs a set of price coefficients from the recorded active inequalities and checks every case with exact rational arithmetic. A unit-mass, nonnegative combination of active inequalities cancels every price coordinate, including the unrestricted offset where present, and forces the same error. This proves both sides of the optimum. [Verification source](replay.py)

Run `python3 -B replay.py | cmp - results.json` in this directory. SciPy is only needed to rediscover active inequalities with `--fit`. These are retrospective information bounds for constant linear prices on this observed fleet. Nonlinear functions and additional program measurements remain separate empirical questions.
