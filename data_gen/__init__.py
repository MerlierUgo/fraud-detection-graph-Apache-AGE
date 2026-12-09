"""Synthetic data generator: Belgian insurance world, injected fraud networks, noisy sources.

Pipeline (see docs/data_generation.md):

    golden world (clean, in memory)          data_gen.world, data_gen.factory
      + benign look-alikes                   data_gen.world
      + injected fraud patterns              data_gen.patterns
      -> noisy source extracts (stg)         data_gen.sources, data_gen.noise
      -> external mocks (ext)                data_gen.external
      -> ground truth (truth)                data_gen.truth
      -> Parquet + manifest, then COPY       data_gen.writer, data_gen.load
"""
