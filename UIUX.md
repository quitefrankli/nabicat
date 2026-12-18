# UI/UX

All UI work must stay consistent with the Honeydew design system in `web_app/static/style.css`. The browsers, devices and input methods every page must support are specified in `openspec/specs/ui-platform-support/spec.md`.

## Cross-browser and cross-device

- Design mobile-first. Prefer responsive units and the existing `@media (max-width: 768px)` breakpoint over fixed sizing.
- Avoid WebKit-only or Chrome-only CSS without fallbacks. Check baseline support before relying on newer APIs such as `:has()`, container queries, or View Transitions.
- Watch for iOS Safari's `100vh` differences and test fixed bottom controls with the mobile keyboard open.
- Thumbnail grids must render tiny placeholder sources and put real URLs in data attributes. Lazy-load with `IntersectionObserver`, serialize requests with a small stagger, and retry failures with cache-busting query parameters. Define stagger and retry constants in `ConfigManager`.

## Design system

- Use the `--hw-*` custom properties defined in `:root` of `style.css` (colors, gradients, shadows, radii, spacing, transitions) instead of hardcoded values.
- Reuse the shared component styles for buttons, cards, forms, navbars, dropdowns, modals, and empty states rather than restyling them per subapp, and the shared utility classes (`.text-sage`, `.bg-honeydew`, `.shadow-soft`, ...).
- Body text uses Nunito and headings Playfair Display, loaded by `root_base.html`. Caveat, loaded there too, is the handwritten accent face for scrapbook captions, notes and labels; do not use it for body text or controls outside Loft's scrapbook look.
- Use `--hw-transition-fast` or `--hw-transition-base` for interactive elements, and the shared `fadeInUp` and `pulse-glow` animations.

## Templates

`root_base.html` → `subpage_base.html` → subapp base → page template
