# Part 2: Build the pipeline, end to end
In this folder is quickshelf_mock.py, a fake quick-commerce platform that runs on your laptop (python quickshelf_mock.py, Python 3.10+, no installs). It serves 14 days of search results and stock for a set of stores and keywords. Its API is described in QUICKSHELF_API.md. It misbehaves the way real platforms do.

## Build what Peakfuel's brand manager needs, each piece feeding the next:

- Crawler. Get all the data. If we stop it halfway and start it again, it must carry on from where it stopped.
- Storage. Put the crawl somewhere the rest of your system reads from. Your choice of what and how.
- Checks. Before anything is shown, decide whether the data can be trusted, and say what was and wasn't measured.
- The page. A brand manager opens this every morning. Build the one page they need.
- Ask-box. An AI chat assistant on the page. The brand manager types questions in plain English, like "how did we do on protein bar this week?", and it answers from your data. Show us how you know its answers are right.
