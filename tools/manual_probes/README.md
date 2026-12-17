# Manual read-only IBKR probes

These probes are opt-in tools. Importing either module does not parse arguments,
create a Gateway client, or connect. Running a probe requires exactly one
explicit session argument. Use `--paper` only for a user-stated Paper session
and `--live` only for a user-stated Live session. A port that contradicts the
selected mode is rejected before the connection starts.

The output directory defaults to `output/manual_probes/`. Each JSON result has
the selected mode in its filename and a UTC timestamp. Both probes are read-only
and do not submit orders.

```text
python tools/manual_probes/probe_targeted_monitor.py --paper
python tools/manual_probes/probe_paper_capabilities.py --paper
```

Use the explicit mode stated for the run. The Paper commands above are examples
and do not themselves authorize a connection.
