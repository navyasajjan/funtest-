/** "YuppTV Web (staging)" → "yupptv-web-staging": matches the backend's slug rule ^[a-z0-9]+(-[a-z0-9]+)*$. */
export function slugify(name: string): string {
  return name
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60)
    .replace(/-+$/, "");
}

export const SLUG_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
