import type { Metadata } from "next";
import { JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";
import { ThemeInitializer } from "@/components/ui/ThemeToggle";

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-plus-jakarta",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "JuruIF — Asisten Akademik Teknik Informatika UIN SGD Bandung",
  description:
    "Chatbot layanan informasi akademik dan administrasi Jurusan Teknik Informatika UIN Sunan Gunung Djati Bandung.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="id"
      className={`dark ${plusJakartaSans.variable} ${jetbrainsMono.variable}`}
      suppressHydrationWarning
    >
      <body className="min-h-dvh bg-[var(--bg-main)] text-[var(--text-primary)] font-sans antialiased">
        <ThemeInitializer />
        {children}
      </body>
    </html>
  );
}
