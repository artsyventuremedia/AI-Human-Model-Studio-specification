import type { Metadata, Viewport } from "next";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Human Model Studio",
  description: "Create, maintain and photograph fictional AI human models — self-hosted.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0b0a12" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
