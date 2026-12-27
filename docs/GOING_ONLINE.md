# Putting the public site online

The public site shows the invented shop, so it contains no H&M data. It takes about half an hour and needs three free accounts, which
only you can make. Prices and limits were checked in December 2026.

| Service | For | Free plan |
| --- | --- | --- |
| [GitHub](https://github.com) | The code | Yes |
| [Neon](https://neon.com) | The database | 1 GB per project. The site needs about 50 MB |
| [Vercel](https://vercel.com) | Running the site | Yes, without a card, for personal projects that make no money |

## 1. Try it here first

Open Docker Desktop, then double-click `try_public_site.bat`. When it says "Uvicorn running", open http://127.0.0.1:8010, choose **Sign
in**, and start with a demo account. Press Ctrl+C in the black window to stop.

## 2. Check the code on GitHub

The code is at https://github.com/SpideyyAatif-max/StyleRank. Make sure the newest version is there. It must never contain `.env`, or anything
from `data` except `data/raw/.gitkeep`. `.gitignore` leaves them out.

## 3. Make the database

1. In Neon, make a new project with PostgreSQL 18, in the Frankfurt region.
2. Choose **Connect** and copy the address that starts with `postgresql://`. It contains a password, so paste it only into Vercel. If anybody else
   has seen it, choose **Reset password** first.

## 4. Start the site

1. In Vercel, choose **Add New > Project** and import the StyleRank repository. Vercel reads `vercel.json` and `pyproject.toml`, so leave
   every build setting as it is.
2. Under **Environment Variables**, add one: name `DATABASE_URL`, value the address from Neon.
3. Choose **Deploy**. The build makes the website and the invented shop, and fills the empty database the first time.
4. Open the address that Vercel gives you, and try a demo account.

Every push to GitHub then puts the new version online by itself. Accounts and orders stay.

## Good to know

- **The first visit after a quiet time** takes a few seconds, while Vercel and Neon wake up.
- **The model:** the site runs a small model trained on the invented shop, saved in `evaluation/public_model`. `stylerank/trees.py` runs it
  without LightGBM, and gives the same scores. If the features or the invented shop change, train that model again with `build-public`,
  and copy `ranker.txt` and `ranker.json` there from `data/models`.
- **Other secrets:** `stylerank/vercel.py` works them out from the database address. After you reset the password in Neon, change
  `DATABASE_URL` in Vercel and choose **Redeploy**. Everybody then has to sign in again.
- **An admin account online:** nobody can register on the public site. In PowerShell in the project folder, run
  `$env:DATABASE_URL = "the Neon address"`, then `.venv\Scripts\python -m stylerank add-user you@example.com --role admin`. Close that
  window afterwards, or later commands will also use the online database.
- **Start over:** delete everything with `setup --reset` in the same way, then choose **Redeploy** in Vercel.
- **Gemini online:** add `LLM` = `gemini` and `GEMINI_API_KEY` in Vercel. The page then says that typed text goes to Google. Google's terms
  ask for the paid tier if people from the EEA, Switzerland or the UK can use the app, and do not allow apps aimed at people under 18.
  Without it, the assistant matches words.
- **Who tries to sign in too often:** each running copy of the site counts attempts per visitor, using the address that Vercel passes on in
  `X-Real-IP`. When Vercel runs more than one copy, each counts for itself.
- **Another host:** `Dockerfile` runs the same site anywhere that runs Docker. `render.yaml` holds the settings for
  [Render](https://render.com), which asks for a card.
