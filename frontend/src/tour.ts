// Match the model and jump buttons to the center of the visible reading area.
export function readingLine() {
  return innerHeight * (matchMedia("(max-width: 760px)").matches ? .70 : .50);
}

export function chapterProgress(chapters: HTMLElement[]) {
  const centers = chapters.map(chapter => {
    const rect = chapter.getBoundingClientRect();
    return rect.top + rect.height / 2;
  });
  const focus = readingLine();
  const i = focus < centers[1] ? 0 : 1;
  const fraction = (focus - centers[i]) / (centers[i + 1] - centers[i]);
  return i + Math.min(1, Math.max(0, fraction));
}
