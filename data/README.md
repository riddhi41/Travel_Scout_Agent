# Data provenance

The saved jobs in jobs.json came from the public Ashby Job Postings API on 12 December 2026. The file contains 1,590 listings from Notion, OpenAI, Ramp, Linear, Replit, Cohere and Perplexity. Full descriptions are omitted. Skill mentions were extracted before descriptions were removed. Individual listing URLs remain in the data.

The dataset represents those employers at that date. It is separate from live searches and provides no claim about total vacancies in a city. Regenerating a report from it uses that snapshot date for recency.

The region names in regions.json were downloaded from [GeoNames admin1CodesASCII](https://download.geonames.org/export/dump/admin1CodesASCII.txt) on 13 December 2026. City names, aliases and countries come from the pinned geonamescache 3.0.0 package.

GeoNames geographical data is provided under [Creative Commons Attribution 4.0](https://www.geonames.org/about.html). Scout resolves places using this dataset and retains the source and GeoNames ID in the resolved location. GeoNames data may lag boundary or population changes.

No job records or pay figures are synthesized. Automated tests use explicitly labeled fixtures under tests/.
