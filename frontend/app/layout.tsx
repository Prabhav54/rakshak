import type { Metadata } from "next";
import { Geist, Geist_Mono, Lora } from "next/font/google";
import Shell from "@/components/Shell";
import { StoreProvider } from "@/lib/store";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });
const lora = Lora({ variable: "--font-lora", subsets: ["latin"], style: ["italic"] });

export const metadata: Metadata = {
  title: "RAKSHAK · Drone Security Analyst Agent",
  description: "An agent that watches the property and remembers what it saw.",
  metadataBase: new URL("https://rakshak-lemon.vercel.app"),
  openGraph: { title: "RAKSHAK · Drone Security Analyst Agent", description: "An agent that watches the property and remembers what it saw." },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} ${lora.variable} antialiased`}>
      <body>
        <StoreProvider>
          <Shell>{children}</Shell>
        </StoreProvider>
      </body>
    </html>
  );
}
