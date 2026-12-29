# Contributing

Use Python 3.10 or newer. Run `python -m pip install -e .` and `python -m unittest discover -s tests -v`. Run the demo and inspect both the success and failure HTML before changing the report layout. Use synthetic input and keep trace output under `.skilltrace/`.

Treat changes to event envelopes and lifecycle rules as compatibility decisions. Update the schema, reference, and tests together. Report privacy concerns with synthetic reproductions and remove credential values, prompts, local paths, and private content before sharing.
