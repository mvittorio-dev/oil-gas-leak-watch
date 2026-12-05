# Contributing

Issues and pull requests are welcome, especially:

- validated calibration factors (radiative-transfer sensitivity, effective-wind relations) with their sources;
- column mappings confirmed against a provider's documentation;
- labelled SAR spots (oil / look-alike) that can train better classifiers.

1. Fork the repo and create a branch.
2. `pip install -e ".[dev]"`
3. Add tests for new behaviour; run `pytest -q`.
4. Open a pull request that describes the problem, the change and any data sources.

Keep the core dependency-light (NumPy / SciPy / pandas / scikit-learn). GIS extras live behind
`.[gis]` and `.[server]`.
