# YAML templates

Put your own simple labels here, one `.yaml` file each. They show up on the start page after a reload, with the ID `templates.<file name>`.

For new labels, use the **label editor** (✎ in the app) instead: it gives you control of the layout, and the labels that come with Tusj are made with it.

```yaml
# jam.yaml
name: {en: Jam, nb: Syltetøy}   # plain text, or one entry per language
icon: 🍓
style: info                     # info (left-aligned) or container (centred)
border: simple                  # none, simple, double or ornate
fields:
  - id: name                    # what the API uses; keep it stable
    type: text                  # the first text field is the headline
    label: {en: Name, nb: Navn}
    required: true
  - id: made
    type: date
    label: {en: Made, nb: Laget}
    default: today
  - id: expires
    type: date-presets
    label: {en: Expires, nb: Holdbar til}
    presets: ["+3m", "+6m", "+1y"]   # d, w, m or y
  - id: allergens
    type: allergens
    label: {en: Allergens, nb: Allergener}
```

YAML templates print on endless tape only.

## premade_food.yaml and spice_jar.yaml

These came with Tusj up to v0.5 and are now designs in the label editor. If you have the files from an earlier version:

- **Unchanged:** they are ignored. You can delete them.
- **Changed by you:** they work as before, and the matching design is not added. Delete the file and restart Tusj to get the design instead.
