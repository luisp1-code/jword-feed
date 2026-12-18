# jword-feed

Collects Canadian jobs from free public sources every 6 hours and saves them to
`data/jobs.json`. The JWord app downloads that one file, so users never use up
any API limits.

## Set up (about 10 minutes, free)
1. Make a free account at github.com.
2. Create a new **public** repository (name it e.g. `jword-feed`).
3. Upload everything in this folder to it, including the hidden `.github` folder
   (drag the whole folder into the repo page, or use GitHub Desktop).
4. In the repo, open **Actions**, pick "Update jobs feed", and click **Run workflow**.
   It runs by itself every 6 hours after that.
5. When it finishes (1-3 minutes), `data/jobs.json` fills up. Open the run log to see
   how many jobs each company gave. "not found" means that company's token is wrong.
6. Your feed address is:
   https://raw.githubusercontent.com/YOUR-USERNAME/YOUR-REPO/main/data/jobs.json

## Adding more employers
Edit `sources.json`. A company's token is in its careers link:
- boards.greenhouse.io/**token** or job-boards.greenhouse.io/**token**  -> greenhouse
- jobs.lever.co/**token**  -> lever
- jobs.ashbyhq.com/**token**  -> ashby
Only Canadian and Canada-remote jobs are kept.
