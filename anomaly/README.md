# Course simulator analysis

This folder is separate from the physical rig and the dashboard. Start with whichever task you need:

| Task | Start here |
| --- | --- |
| Find the figures and metrics for the report | [11 December campus replay](results/campus-replay.md), [timeline PDF](results/campus-timeline.pdf), [metrics JSON](results/campus-metrics.json) |
| Replay the saved campus capture or collect a new one | [Campus capture and replay guide](campus-capture.md), using `detector.py` |
| Try the baseline method on generated data without a broker | [Synthetic fixtures and replay guide](synthetic-replay.md), using `make_fixtures.py` and `replay.py` |

The campus results are retrospective: the recorded data helped tune the revised detector. They do not establish how it performs on unseen data.

Run the Python tests from the repository root:

```sh
python3 -m unittest discover -s anomaly -v
```
