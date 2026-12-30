"""Live test with synthetic shapes only. No camera, keys or responses logged."""
import argparse
import base64
import re
from time import monotonic

from PIL import Image, ImageDraw
from io import BytesIO

from .client import chat, request, MODELS, Failure


def shape(n):
    image = Image.new("RGB", (320, 320), "white")
    d = ImageDraw.Draw(image)
    if n == 0:
        d.ellipse((50, 50, 270, 270), fill="black")
    elif n == 1:
        d.rectangle((50, 50, 270, 270), fill="black")
    else:
        d.polygon([(160, 40), (30, 270), (290, 270)], fill="black")
    buf = BytesIO()
    image.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODELS, default="gemma")
    model = MODELS[parser.parse_args().model]
    if model not in [x["id"] for x in request("/models")["data"]]:
        raise Failure("model_not_listed")
    print("Model available:", model, flush=True)
    if "OK" not in chat("Reply with just OK.", tokens=64, model=model).upper():
        raise Failure("text_probe")
    print("Text OK", flush=True)
    names = ["circle", "square", "triangle"]
    for order in [[2], [0,2,1,1,0,2], [2,0,1,1,2,0]]:
        start = monotonic()
        answer = chat(f"List the shape in each of these {len(order)} images in input order. "
                      "Exactly one word per image: circle, square or triangle. "
                      "Include duplicates. Return only the comma separated list.",
                      [shape(i) for i in order], 128, model=model)
        found = re.findall("circle|square|triangle", answer.lower())
        ok = found == [names[i] for i in order]
        print(len(order), "images", found, "match", ok,
              round(monotonic()-start, 2), "s", flush=True)
        if not ok:
            raise Failure("shape_order")


if __name__ == "__main__":
    try:
        main()
    except Failure as exc:
        raise SystemExit(str(exc)) from None

