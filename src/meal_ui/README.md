# Meal calculator

From the repository root, run this command in a Python 3.10+ environment with
`numpy` and `toml` from the project's requirements.

```sh
python -B src/scripts/meal_ui.py
```

Open [the calculator](http://127.0.0.1:8765/) locally. Use `--port 8766` if
the default port is busy. Stop the server with Ctrl+C.

- Select **Clear example** to start from scratch, or edit the example directly.
- Search by food name. Press `/` to focus search and use the arrow keys and
  Enter to choose a result. Each selection starts at one catalog serving.
- Enter a positive amount in the displayed unit. When units differ, the UI
  omits the combined amount. Calories and nutrients still update.
- **View all nutrients** shows the available label data. The ring compares
  protein, carbohydrate and fat by weight. Calories come from the food records.
  Missing nutrients can leave totals incomplete. Incompatible nutrient units
  cause the model to reject the combination.
- **Save meal** keeps a named copy in this browser. Opening a saved meal
  replaces the draft with an editable copy. Drafts and saved meals use local
  storage for the current host and port. Clearing site data removes them.

The local server reads the configured food catalog on startup, falling back
to its adjacent `.bak` if the main file is absent. Restart after changing the
catalog. The UI uses the batch importer's food selection and the notebook's
`ConsumptionRecord` calculations. It never imports a batch or writes to the
catalog, intake logs, or fridge.

<details>
<summary>Artwork and generation prompts</summary>

The built-in image generation tool produced the two transparent PNGs. They
were resized for the UI. The food pictures are illustrative.

**[harvest.png](harvest.png)**

Create one transparent PNG illustration for a food journal website masthead. Horizontal, extra wide low panoramic composition, width to height ratio of the actual artwork 3.5 to 1. Entire isolated still life visible, small transparent margin. Charming artisanal Mediterranean cookbook illustration, hand painted gouache with a textured dry brush and colored pencil, subtle rough stippling and painterly highlights, confident simplified lively shapes in rich natural colors. No black outline. From the left a few detached basil leaves then a ripe vermilion tomato with green calyx in front of basil, in the center a halved avocado tilted diagonally with yellow-green flesh and a glossy chestnut pit, behind and to its right a single orange carrot laid nearly horizontal with delicate feathery carrot greens extending out at the far right, and in front of the carrot half a lemon and a tiny garlic clove. Loose dark peppercorns and a couple scattered tiny leaves. Items overlap slightly in one beautiful continuous, low horizontal still life with very subtle grounding strokes only. NO text, no backdrop, no plate, no utensils, no border. Genuinely transparent background.

**[foods.png](foods.png)**

One square 4 by 4 sprite sheet of exactly 16 separate small isolated food illustrations on transparent background for a food journal app. Uniform invisible grid with all square cells of equal size, gutters. Center every subject entirely in its own cell with generous padding, absolutely no overlap. NO text labels, no borders, no grid lines, no backgrounds, no extra elements. All 16 icons hand painted in a charming Mediterranean cookbook illustration style, rich textured gouache and colored pencil, lively simplified shapes and realistic natural saturated colors without outline. Items in reading order, four per row:
First row: one golden grilled chicken breast with grill marks; small blue ceramic bowl of fluffy light brown rice; one green broccoli floret; one halved avocado with a brown pit.
Second row: single red ripe tomato; two brown eggs one cracked open with yolk; red apple with a leaf; single orange carrot with a tuft of green tips.
Third row: golden banana bunch; green leafy spinach leaves; pink salmon filet; small bowl of oatmeal.
Fourth row: a cluster of blueberries; a small clear glass of milk; two slices of brown bread; a wedge of golden Swiss cheese.
Genuinely transparent background. Keep the 4 x 4 placement exact, equal cell sizes.

</details>
