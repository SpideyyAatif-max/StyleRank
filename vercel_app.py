"""What Vercel runs for visitors. See stylerank/vercel.py."""
from stylerank import config
from stylerank.vercel import settings

settings()

from stylerank.api import create_app  # noqa: E402  (the settings have to be there first)

app = create_app(site=config.ROOT / "frontend" / "dist", wait_for_models=True)
