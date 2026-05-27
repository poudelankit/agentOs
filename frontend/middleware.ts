import { NextRequest, NextResponse } from "next/server";

/**
 * Route protection middleware.
 *
 * Public routes (no auth required): /, /login, /register, /docs, /api/*
 * Everything else requires the "agentos-auth" persisted store to have an
 * accessToken. We read directly from the cookie that Zustand persist writes.
 */

const PUBLIC_PATHS = new Set(["/", "/login", "/register"]);
const PUBLIC_PREFIXES = ["/api/", "/_next/", "/favicon", "/robots", "/sitemap"];

function isPublic(pathname: string): boolean {
  if (PUBLIC_PATHS.has(pathname)) return true;
  return PUBLIC_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;

  if (isPublic(pathname)) return NextResponse.next();

  // Zustand persist stores to localStorage (client-only) so we can't read it
  // in edge middleware. Instead we check a lightweight session cookie that
  // the login/register pages set. If absent, redirect to /login.
  const sessionToken = request.cookies.get("agentos_session")?.value;

  if (!sessionToken) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("next", pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  // Run on all routes except static assets handled by Next.js internals
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|robots.txt|sitemap.xml).*)",
  ],
};
