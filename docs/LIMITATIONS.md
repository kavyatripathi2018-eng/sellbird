# Known limitations

## Simulated

- **The demo data is invented.** Northlane Software, its products, the eight prospects, their web pages and the twelve replies are made up. They are inputs only. No profile, score or email is stored with them. The replies carry the label a person would give, used only to check the model's answer afterwards.
- **The replies are pasted in.** Harvey doesn't connect to a mailbox.
- **Unit tests use a stand-in for the model.** `harvey offline-test` uses the real one.

## Not included

- **Sending email.** Harvey writes drafts to copy or export. The original's sending code relied on services this version can't use.
- **Finding or checking email addresses.** Add them yourself or import them.
- **A hosted version.** The brief asks for local inference, so it runs on your computer.
- **One company at a time**, with as many products as you like, and no user accounts.

## Needs the internet

Installing, finding businesses on OpenStreetMap, and reading websites. Everything else works offline.

## Quality

- **A small model makes mistakes.** It can miss a signal, over-read a weak one or misjudge a reply. Read every draft before using it.
- **It is slow without a GPU.** On the test laptop each step takes 10 to 40 seconds, and all eight prospects for two products took about half an hour.
- **Replies that ask a question are often labelled "question"** even when the person is clearly interested. That was both misses out of 12.
- **The scoring was tuned on the demo data.** Eight invented prospects show that it works, not how accurate it is on real companies.
- **It needs free memory.** The model takes about 3.2 GB, and the test laptop was down to 0.4 GB free during one run. Close other programs first.
- **Results vary** a little between runs.
- **Research is only as good as the saved pages.** A thin website gives thin research.
- **The number check on emails** catches invented figures, not invented claims in words.
- **Written for English.** Other languages may work but weren't tested.
- **OpenStreetMap is patchy.** It has shops and clinics, few trades that work from a van, and only covers the business types in `research/discover.py`.
- **Offline mode covers Harvey's own process.** The crawler and browser run as separate processes, so Harvey refuses to start them in offline mode. Turning Wi-Fi off is still the stronger test.
- **AMD and Apple GPU detection** is written but has only been tested on a Windows laptop without a GPU.
