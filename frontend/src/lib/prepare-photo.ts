const MAX_SIDE = 1600;

export async function preparePhoto(source: Blob) {
  const image = await createImageBitmap(source);
  try {
    const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.width * scale));
    canvas.height = Math.max(1, Math.round(image.height * scale));
    const context = canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("Photo canvas unavailable");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    // Encode the resized pixels, without copying the original EXIF or GPS metadata.
    const bytes = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob((blob) => {
        if (blob?.type === "image/jpeg") resolve(blob);
        else reject(new Error("Photo encoding failed"));
      }, "image/jpeg", 0.85);
    });
    return { bytes, width: canvas.width, height: canvas.height };
  } finally {
    image.close();
  }
}
