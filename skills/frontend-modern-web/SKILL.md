---
name: frontend-modern-web
description: Production architecture, component design, performance optimization, accessibility, and type safety rules for modern web applications built with TypeScript, React, and Next.js. Use whenever designing, implementing, refactoring, or reviewing React components, hooks, state management, client/server boundaries, API data fetching, form validation, or web UI security.
---

# Modern Frontend & React Development Rules

## 0. Precedence & Architecture
1. The repo's existing framework conventions (Next.js, Vite, Remix), state management patterns, and UI library (Tailwind, shadcn/ui, MUI) win.
2. **Feature-Driven Architecture**:
   - Organize by domain feature rather than technical type:
     - `src/features/<feature-name>/`:
       - `components/`: UI components scoped strictly to this feature.
       - `hooks/`: Custom hooks encapsulated for this feature.
       - `api/`: API client functions, endpoints, and TanStack Query options.
       - `types/`: Domain TypeScript types and interfaces.
     - `src/components/ui/`: Shared primitive, domain-agnostic UI widgets (buttons, dialogs, inputs).
     - `src/lib/`: Shared utilities, API client instances, and configuration.
3. **Server vs Client Boundaries (Next.js App Router)**:
   - Default to Server Components (`RSC`) for data fetching, static rendering, and layout wrappers.
   - Push `'use client'` directives as far down the component tree as possible to leaf components requiring user interactivity, state, browser APIs, or event listeners.

## 1. TypeScript & Strict Type Safety
- Enable strict mode (`"strict": true` in `tsconfig.json`). Never use `any`; use `unknown` with type narrowing when the shape is uncertain.
- Props must be declared via explicit `type` or `interface`.
- Use discriminated unions for multi-state representations:
  ```typescript
  type AsyncState<T> =
    | { status: "idle" }
    | { status: "loading" }
    | { status: "success"; data: T }
    | { status: "error"; error: Error };
  ```
- Map API request and response types directly from backend OpenAPI/JSON schemas rather than hand-crafting drifting types.

## 2. State Management & Data Fetching
- **Server State vs Client State**:
  - Never duplicate server data into local `useState`. Use **TanStack Query (React Query)** or **SWR** for server state caching, background refetching, and pagination.
  - Use lightweight stores (e.g., **Zustand**) for global client state (theme, sidebar open/closed, multi-step wizard state).
  - Use `useState` or `useReducer` for strictly local, component-scoped UI state.
- **Form State & Validation**:
  - Use **React Hook Form** combined with **Zod** schema validation for all non-trivial forms.
  - Validate inputs on blur/submit with clear, accessible inline error feedback.

## 3. Web Performance & Core Web Vitals
- **Code Splitting & Lazy Loading**:
  - Lazy load heavy client modals, charting libraries, and below-the-fold interactive components using `React.lazy()` or `next/dynamic`.
- **Render Optimization**:
  - Avoid premature `useMemo` / `useCallback`. Apply them when passing callbacks to memoized children (`React.memo`) or calculating heavy computational transforms.
  - Always provide stable, unique `key` props (never use array indices for dynamic or reorderable lists).
- **Asset Optimization**:
  - Optimize images using responsive formats (WebP/AVIF), explicit width/height to eliminate Cumulative Layout Shift (CLS), and priority flags for LCP images.
  - Virtualize long lists (> 100 items) using `@tanstack/react-virtual` to keep DOM node counts low.

## 4. Frontend Security & XSS Prevention
- **Eliminate XSS**:
  - Never use `dangerouslySetInnerHTML` unless explicitly sanitized using `DOMPurify.sanitize()`.
  - Validate and sanitize dynamic links in `href` to forbid `javascript:...` URI execution schemes.
- **Token Storage**:
  - Store sensitive authentication session tokens in `HttpOnly; Secure; SameSite=Lax` cookies set by the backend server.
  - Avoid persisting long-lived JWTs in `localStorage` or `sessionStorage` where they are vulnerable to exfiltration via malicious scripts or third-party dependencies.

## 5. Accessibility (a11y) & UX Standards
- **Semantic HTML**: Use native semantic tags (`<main>`, `<header>`, `<nav>`, `<article>`, `<button>`, `<dialog>`) instead of nested `<div>` wrappers with click handlers.
- **Keyboard Navigation & Focus**:
  - Ensure every interactive element is focusable via keyboard (`Tab`), with clearly visible focus rings.
  - Support `Escape` key listeners to dismiss modals, drawers, and menus.
- **Screen Reader Support**: Provide descriptive `aria-label` or `aria-labelledby` for icon-only buttons.
- **Resilience**: Wrap key application sections in React Error Boundaries to prevent a single rendering error from blanking the entire page.

## 6. Done Checklist
- [ ] Feature-based modular directory structure used.
- [ ] Strict TypeScript types with zero `any`.
- [ ] Server components used by default; `'use client'` kept at leaf components.
- [ ] Server state managed via TanStack Query/SWR (no manual `useEffect` fetching).
- [ ] Forms validated with Zod and React Hook Form.
- [ ] Semantic HTML and accessible keyboard navigation verified.
- [ ] No unsanitized `dangerouslySetInnerHTML` or vulnerable link schemes.
- [ ] `eslint`, `prettier`, and TypeScript checks pass clean.

```tsx
// Pattern: Typed Component with TanStack Query and Semantic HTML
import React from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchUserOrders } from "../api/orders";
import type { Order } from "../types";

interface OrderListProps {
  userId: string;
}

export const OrderList: React.FC<OrderListProps> = ({ userId }) => {
  const { data: orders, isLoading, isError, error } = useQuery<Order[]>({
    queryKey: ["orders", userId],
    queryFn: () => fetchUserOrders(userId),
    staleTime: 60 * 1000,
  });

  if (isLoading) {
    return <div role="status" aria-label="Loading orders" className="animate-pulse h-32 bg-gray-100 rounded" />;
  }

  if (isError) {
    return (
      <div role="alert" className="p-4 bg-red-50 text-red-700 rounded">
        Failed to load orders: {error instanceof Error ? error.message : "Unknown error"}
      </div>
    );
  }

  return (
    <section aria-labelledby="orders-heading">
      <h2 id="orders-heading" className="text-xl font-semibold mb-4">Your Orders</h2>
      {orders?.length === 0 ? (
        <p className="text-gray-500">No orders found.</p>
      ) : (
        <ul className="divide-y divide-gray-200" role="list">
          {orders?.map((order) => (
            <li key={order.id} className="py-3 flex justify-between">
              <span className="font-medium">Order #{order.id}</span>
              <span className="text-gray-600">${order.totalAmount.toFixed(2)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
};
```
