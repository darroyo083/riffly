declare module 'canvas-dither' {
  const dither: { bayer(image: ImageData, threshold: number): ImageData };
  export default dither;
}
