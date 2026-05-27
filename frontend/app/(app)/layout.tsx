"use client";

import { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import {
  Bot, LayoutDashboard, Settings, LogOut, User, ChevronDown,
  Database, Activity,
} from "lucide-react";
import { useAuthStore } from "@/stores/authStore";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/projects", label: "Projects", icon: LayoutDashboard },
  { href: "/settings/providers", label: "Providers", icon: Database },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, isAuthenticated, logout, fetchMe } = useAuthStore();

  // Hydrate user on mount if token exists but user isn't loaded yet
  useEffect(() => {
    if (isAuthenticated && !user) {
      fetchMe();
    }
    if (!isAuthenticated) {
      router.replace("/login");
    }
  }, [isAuthenticated, user, fetchMe, router]);

  const handleLogout = () => {
    logout();
    router.push("/login");
  };

  if (!isAuthenticated) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-gray-400 text-sm">Redirecting…</div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-50 flex">
      {/* Sidebar */}
      <aside className="w-56 bg-white border-r flex flex-col shrink-0">
        {/* Logo */}
        <div className="px-5 py-4 border-b">
          <Link href="/projects" className="flex items-center gap-2 hover:opacity-80 transition">
            <Bot className="h-6 w-6 text-blue-600" />
            <span className="font-bold text-lg">AgentOS</span>
          </Link>
        </div>

        {/* Nav */}
        <nav className="flex-1 px-3 py-4 space-y-0.5">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const isActive = pathname === href || pathname.startsWith(href + "/");
            return (
              <Link
                key={href}
                href={href}
                className={cn(
                  "flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition",
                  isActive
                    ? "bg-blue-50 text-blue-700"
                    : "text-gray-600 hover:text-gray-900 hover:bg-gray-100"
                )}
              >
                <Icon className="h-4 w-4" />
                {label}
              </Link>
            );
          })}
        </nav>

        {/* User section */}
        <div className="border-t px-3 py-3">
          <div className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm">
            <div className="h-7 w-7 rounded-full bg-blue-100 flex items-center justify-center shrink-0">
              <User className="h-3.5 w-3.5 text-blue-600" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="font-medium text-gray-900 truncate">
                {user?.display_name ?? user?.email ?? "Account"}
              </p>
              {user?.display_name && (
                <p className="text-xs text-gray-400 truncate">{user.email}</p>
              )}
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm text-gray-500 hover:text-red-600 hover:bg-red-50 transition mt-1"
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 min-w-0 overflow-auto">
        {children}
      </div>
    </div>
  );
}
