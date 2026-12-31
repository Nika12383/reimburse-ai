from PIL import Image, ImageOps


def crop_white_margins(image):
    # Work on a small preview for faster detection.

    preview = image.convert("L")
    preview.thumbnail((900, 900))

    width, height = preview.size

    if min(width, height) < 40:
        return image

    pixels = preview.load()

    # Only crop images that have a mostly white border.

    border = (
        [pixels[x, 0] for x in range(width)]
        + [pixels[x, height - 1] for x in range(width)]
        + [pixels[0, y] for y in range(height)]
        + [pixels[width - 1, y] for y in range(height)]
    )

    white_ratio = sum(
        p >= 230 for p in border
    ) / len(border)

    if white_ratio < 0.88:
        return image

    # Count dark pixels in every row and column.

    rows = [0] * height
    columns = [0] * width

    for y in range(height):
        for x in range(width):
            if pixels[x, y] < 210:
                rows[y] += 1
                columns[x] += 1

    active_rows = [
        y for y, count in enumerate(rows)
        if count >= max(3, width * 0.006)
    ]

    active_columns = [
        x for x, count in enumerate(columns)
        if count >= max(3, height * 0.004)
    ]

    # Ignore isolated marks or dust.

    def supported(indices):
        active = set(indices)

        return [
            i for i in indices
            if sum(
                j in active
                for j in range(i - 4, i + 5)
            ) >= 3
        ]

    active_rows = supported(active_rows)
    active_columns = supported(active_columns)

    if not active_rows or not active_columns:
        return image

    # Leave additional space around detected content.

    pad_x = max(12, round(width * 0.06))
    pad_y = max(12, round(height * 0.06))

    left = max(0, min(active_columns) - pad_x)
    top = max(0, min(active_rows) - pad_y)

    right = min(
        width,
        max(active_columns) + pad_x + 1
    )

    bottom = min(
        height,
        max(active_rows) + pad_y + 1
    )

    # Avoid suspiciously aggressive cropping.

    if (
        (right - left) < width * 0.15
        or (bottom - top) < height * 0.15
    ):
        return image

    if (
        (right - left) * (bottom - top)
        >= width * height * 0.90
    ):
        return image

    # Convert preview coordinates to original coordinates.

    scale_x = image.width / width
    scale_y = image.height / height

    return image.crop((
        int(left * scale_x),
        int(top * scale_y),
        min(image.width, round(right * scale_x)),
        min(image.height, round(bottom * scale_y))
    ))


def preprocess_receipt(
    source,
    destination,
    max_side=2200
):
    with Image.open(source) as opened:

        # Correct orientation using EXIF metadata.

        image = ImageOps.exif_transpose(
            opened
        ).convert("RGB")

    image = crop_white_margins(image)

    # Reduce excessively large images.
    # Smaller images are not enlarged.

    image.thumbnail(
        (max_side, max_side),
        Image.Resampling.LANCZOS
    )

    image.save(
        destination,
        format="PNG"
    )