# Dex Animation: YouTube → Notion stats sync

This sync runs on GitHub every 15 minutes. It does two things:
- It updates the **Channel Stats** database under *Dex Animation Youtube Planner → Channel Dashboard*. That's your subscribers, total views and video count.
- It updates **Views / Likes / Comments** for every row in **Youtube Videos** that has a YouTube URL.

## Setup (about 15 minutes, one time)

### 1. Get a YouTube API key
1. Go to https://console.cloud.google.com/ and create a project, for example "Dex Stats".
2. Open **APIs & Services → Library**, search **YouTube Data API v3** and click **Enable**.
3. Open **APIs & Services → Credentials → Create credentials → API key**. Copy the key.
4. Optional but recommended: click the key, choose **Restrict key** and allow only *YouTube Data API v3*.

### 2. Find your channel ID
Go to YouTube Studio → **Settings → Channel → Advanced settings**. Copy the **Channel ID**, which starts with `UC`.
You can use your handle instead, for example `@DexAnimation`.

### 3. Create a Notion integration
1. Go to https://www.notion.so/profile/integrations, click **New integration**, name it "YouTube Sync" and choose your workspace. Keep the type **Internal**.
2. Copy the **Internal Integration Secret**.
3. In Notion, open **Dex Animation Youtube Planner**. Click **••• → Connections → Add connections** and pick **YouTube Sync**.
   The sub-pages and databases inherit this connection.

### 4. Put the code on GitHub
1. Create a new **public** repository on GitHub, for example `dex-youtube-sync`.
   Public repos get unlimited free Actions minutes. Your keys still stay hidden in Secrets.
   A private repo would run out of free minutes at a 15-minute schedule (see the note below).
2. Upload `sync.py` and the `.github/workflows/sync.yml` file and keep that exact folder path.
3. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `YOUTUBE_API_KEY`: the key from step 1
   - `NOTION_TOKEN`: the secret from step 3
   - `YT_CHANNEL_ID`: your `UC…` ID, or add `YT_HANDLE` with your handle instead
4. Go to the **Actions** tab, open **Sync YouTube stats to Notion** and click **Run workflow** to test it.
   A green check means your dashboard now has numbers.

## Good to know
- **Adding new videos:** paste the YouTube link into the row's **URL** column. The next sync fills in its stats. Shorts, watch and youtu.be links all work.
- **Timing:** GitHub runs scheduled jobs roughly every 15 minutes. Under load a run can start a few minutes late.
- **Inactivity:** GitHub pauses schedules on repos with no activity for 60 days. If that happens, just click "Enable workflow" again.
- **Subscriber count:** YouTube rounds public subscriber counts once you pass 1,000. For example, 1,234 shows as 1,230. Under 1,000 the count is exact.
- **API quota:** each sync uses about 2 of your 10,000 free daily YouTube units. That's about 200 a day, nowhere near the limit.
- **Private repo instead?** Change the cron line to `*/30 * * * *` (every 30 minutes) to stay inside the free 2,000 minutes a month.
