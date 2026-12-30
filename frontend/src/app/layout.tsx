import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Order Operations",
  description: "Unified e-commerce order lifecycle operations",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}

