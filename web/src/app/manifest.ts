import type { MetadataRoute } from "next";

// Makes the site installable as an app (Chrome, Edge, Android; Safari via Add to Home Screen).
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "TransitIQ: Boston transit, measured",
    short_name: "TransitIQ",
    description: "When to leave for the T, from a year of real MBTA trips.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#f4f6fb",
    theme_color: "#1e1b4b",
    orientation: "portrait",
    categories: ["travel", "navigation"],
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "Plan a trip", url: "/plan", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "My trips", url: "/commutes", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "Live map", url: "/map", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
    ],
  };
}
