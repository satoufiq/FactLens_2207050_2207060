# FactLens model training

The notebooks that trained the models the website serves. They run on a Kaggle T4
GPU, never on the application server, and this folder is not deployed.

| Model | Notebook | Where it runs | Output goes to |
|---|---|---|---|
| BanglaVerify v2 | [banglaverify.ipynb](banglaverify.ipynb), second cell (the first cell is v1, the third packs the files) | Kaggle, dataset `hrithikmajumdar/bangla-fake-news` (BanFakeNews-2.0) | `models/banglaverify/` |
| ImageAuth | [imageauth.ipynb](imageauth.ipynb), run log in [imageauth_log.txt](imageauth_log.txt) | Kaggle, two T4 GPUs, `HF_TOKEN` as a Kaggle secret | `models/imageauth/` |
| ScamNet-BN | not in the repository yet: save it here as `scamnet.ipynb` | | `models/scamnet/` |

## Do the notebooks match the served models?

**ImageAuth: yes.** The weights this run saved (`imageauth_dinov3l_lora.pt`,
`imageauth_config.json`) are byte-for-byte the files in `models/imageauth/`
(compared by SHA-256). The Kaggle export was one plain script; here it is one
notebook cell with the same text.

**BanglaVerify: same code, a different run.** The architecture, cleaning and
settings are the served ones, but the numbers saved in this notebook differ slightly
from `models/banglaverify/banglaverify_v2_config.json`:

| | This notebook | Served model |
|---|---|---|
| Threshold, article / short text | 0.675 / 0.490 | 0.650 / 0.485 |
| Macro F1, full article | 0.9116 | 0.9103 |
| Macro F1, headline only | 0.8950 | 0.8946 |

**ScamNet-BN: cannot be checked** until its notebook is added.

## Replacing a model

Copy the new output folder over the one under `models/`, then restart the service.
Thresholds and temperatures are read from the config file that comes with the
weights. Record the new numbers in `models/registry.json`.
