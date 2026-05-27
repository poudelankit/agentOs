import type { Metadata } from "next";
import "./globals.css";
import { QueryProvider } from "@/components/providers/QueryProvider";
import { Toaster } from "sonner";

// next/font/google fetches fonts at build time and fails in Docker (no internet).
// Font is applied via globals.css using Tailwind's font-sans system-font stack.

export const metadata: Metadata = {
  title: "AgentOS — Multi-Agent Orchestration Platform",
  description:
    "Production-grade platform for creating and running multi-agent AI project teams.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full">
      <body className="h-full bg-background text-foreground">
        <QueryProvider>
          {children}
          <Toaster position="top-right" richColors />
        </QueryProvider>
      </body>
    </html>
  );
}
