# Putting the public site online

The public site shows the invented shop, so it contains no H&M data. It takes about half an hour and needs three free accounts, which
only you can make. Prices and limits were checked in December 2026.

| Service | For | Free plan |
| --- | --- | --- |
| [GitHub](https://github.com) | The code | Yes |
| [Neon](https://neon.com) | The database | 1 GB per project. The site needs about 50 MB |
| [Render](https://render.com) | Running the site | Yes. It sleeps after 15 minutes without visitors, and the next visitor waits about a minute |

## 1. Try it here first

Open Docker Desktop, then double-click `try_public_site.bat`. When it says "Uvicorn running", open http://127.0.0.1:8010, choose **Sign
in**, and start with a demo account. Press Ctrl+C in the black window to stop.

## 2. Check the code on GitHub

The code is at https://github.com/SpideyyAatif-max/StyleRank. Make sure the newest version is there. It must never contain `.env`, or anything
from `data` except `data/raw/.gitkeep`. `.gitignore` leaves them out.

## 3. Make the database

1. In Neon, make a new project with PostgreSQL 18, in the Frankfurt region.
2. Choose **Connect** and copy the address that starts with `postgresql://`. It contains a password, so paste it only into Render.

## 4. Start the site

1. In Render, choose **New > Blueprint** and pick your GitHub repository. Render reads `render.yaml`.
2. It asks for one value, `DATABASE_URL`. Paste the address from Neon.
3. Choose **Apply**. The first build takes several minutes. The first start also fills the database.
4. Open the address that Render gives you, and try a demo account.

## Good to know

- **An admin account online:** nobody can register on the public site. In PowerShell in the project folder, run
  `$env:DATABASE_URL = "the Neon address"`, then `.venv\Scripts\python -m stylerank add-user you@example.com --role admin`. Close that
  window afterwards, or later commands will also use the online database.
- **Start over:** delete everything with `setup --reset` in the same way, then choose **Manual Deploy** in Render.
- **Gemini online:** add `LLM` = `gemini` and `GEMINI_API_KEY` in Render. The page then says that typed text goes to Google. Google's terms
  ask for the paid tier if people from the EEA, Switzerland or the UK can use the app, and do not allow apps aimed at people under 18.
  Without it, the assistant matches words.
- **Who tries to sign in too often:** the site counts attempts per visitor, using the address that Render passes on in `CF-Connecting-IP`.
  If sign-ins stop for everybody at once, that header is missing. Tell Claude.
