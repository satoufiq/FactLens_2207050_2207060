import os
import sys

from transformers import AutoModel

MODEL_ID = "facebook/dinov3-vitl16-pretrain-lvd1689m"
target = sys.argv[1] if len(sys.argv) > 1 else os.path.join("models", "imageauth", "backbone")
token = os.environ.get("HF_TOKEN")
if not token:
    sys.exit("Set HF_TOKEN first (a Hugging Face token whose account has accepted the DINOv3 licence).")
print(f"downloading {MODEL_ID} (about 1.2 GB) to {target}")
AutoModel.from_pretrained(MODEL_ID, token=token).save_pretrained(target)
print("done")
