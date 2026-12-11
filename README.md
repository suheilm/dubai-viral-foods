# Dubai Viral Foods

A small web app that ranks Dubai's most viral dishes and lets people vote on whether they live up to the hype.

> **The data is made up.** The dishes, vendors and numbers are samples, and the photos show similar dishes.

![The app's home page, showing the three most viral dishes](docs/screenshot.png)

## What it does

- Ranks the top 10 dishes by a 0–100 virality score, with photo cards, a table and a chart
- Filters by area, cuisine, verdict or fast-rising dishes
- Takes a thumbs up or down on each dish
- Compares those votes with the hype to label dishes 🔥 Worth the hype, 😬 Overhyped or 💎 Hidden gem

## Run it

You need Python 3 (tested on 3.12). From the project folder, on macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py
```

On Windows, use `.venv\Scripts\` in place of `.venv/bin/`.

Then open http://localhost:8501. If Streamlit asks for an email address, press Enter to skip.

## How it works

### Virality score

| Measure | Weight |
|---|---|
| Mentions | 40% |
| Views | 30% |
| Weekly growth | 30% |

Each measure is scaled from 0 (the lowest dish in the list) to 100 (the highest) before weighting. Filters don't change a dish's score. Dishes growing 25% or more a week get a 🚀 Rising fast tag.

### Verdicts

Votes never change the virality score. A dish can get a verdict once it has 3 votes:

| Virality score | 70% or more thumbs up | Under 50% thumbs up |
|---|---|---|
| **Top half of all dishes** | 🔥 Worth the hype | 😬 Overhyped |
| **Bottom half** | 💎 Hidden gem | No verdict |

Dishes from 50% up to 70% get no verdict. You can change these limits at the top of `app.py`.

## Architecture

![Component diagram: the user interface calls the CSV loader, virality scoring, votes and verdicts, and photo lookup. The CSV loader, votes and photos use files on disk.](docs/architecture.png)

The green boxes are parts of `app.py`, and an arrow means "uses".

| Component | Main functions |
|---|---|
| User interface | `show_cards`, `show_card`, `show_details`, `show_vote_buttons`, `show_photo`, and the page code at the end of the file |
| CSV loader | `load_dishes` |
| Virality scoring | `add_scores`, `scale` |
| Votes and verdicts | `save_vote`, `add_votes`, `get_verdict`, `thumbs_text`, `run_sql` |
| Photo lookup | `image_path`, `image_data` |

The diagram's source is [docs/architecture.mmd](docs/architecture.mmd), in Mermaid format.

## Use your own dishes

Replace `data/dishes.csv`, keeping these columns, and refresh the page:

| Column | Meaning | Example |
|---|---|---|
| `dish` | Dish name | Hummus Fries |
| `vendor` | Who sells it | Chickpea Social |
| `area` | Dubai neighbourhood | JLT |
| `cuisine` | Type of food | Levantine |
| `price_aed` | Price in dirhams | 29 |
| `mentions` | Mentions in the last 30 days | 760 |
| `views` | Views in the last 30 days | 350000 |
| `weekly_growth_pct` | Growth in the last week, in % | -3 |

Every cell needs a value. The app shows an error if a column is missing or a value is blank or not a number.

**Photos:** add a JPG to `images/`, named after the dish in lowercase with hyphens. For example, "Hummus Fries" becomes `hummus-fries.jpg`.

**Renaming:** votes are stored by dish and vendor name, so renaming either one disconnects its votes.

## Known limits

- **Repeat votes:** there's no sign-in, so refreshing the page lets someone vote again.
- **Vote storage:** votes live in `data/ratings.db`, which is created on first run. Hosts that don't keep files, such as Streamlit Community Cloud, may erase it.

## Photo credits

Photos are from Wikimedia Commons, cropped to fit. The photographers, licences and sources are in [images/credits.csv](images/credits.csv).
