# Tests ohne echte Demos

`demoparser2.py` ist eine Attrappe des echten Parsers. Sie liest simulierte „Demos“ (JSON), die `gen_demos.py` erzeugt.
Damit lässt sich der komplette Tracker ohne CS2 durchspielen.

```bash
python tests/gen_demos.py /tmp/cs2-test/demos
# config.json: "auto_detect_cs2_replays": false, "demo_folders": ["/tmp/cs2-test/demos"]
PYTHONPATH=tests python cs2tracker.py --no-open
```

Unter Windows statt `PYTHONPATH=tests` vorher `set PYTHONPATH=tests` ausführen.
