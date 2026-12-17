# Design System Documentation

## Overview

This directory contains the modern design system for the Options Analysis System WebUI. The design system is built using SCSS and compiled to CSS.

## Structure

```
css/
├── design-system/          # Design tokens and system files
│   ├── _variables.scss     # All design tokens (colors, spacing, etc.)
│   ├── _colors.scss        # Color system with theme support
│   ├── _typography.scss    # Typography system
│   ├── _spacing.scss       # Spacing utilities (8px grid)
│   └── _animations.scss    # Animation system
├── main.scss               # Main entry point
├── main.css                # Compiled CSS (generated)
└── main.css.map            # Source map (generated)
```

## Design Tokens

### Colors

The design system uses CSS custom properties for colors, supporting both light and dark themes:

- **Primary Colors**: `--color-primary`, `--color-primary-dark`, `--color-primary-light`
- **Semantic Colors**: `--color-success`, `--color-danger`, `--color-warning`, `--color-info`
- **Surface Colors**: `--color-background`, `--color-surface`, `--color-surface-elevated`
- **Text Colors**: `--color-text-primary`, `--color-text-secondary`, `--color-text-tertiary`
- **Border Colors**: `--color-border`, `--color-border-light`

### Typography

- **Font Families**: `--font-family-base`, `--font-family-mono`
- **Font Sizes**: `--font-size-xs` through `--font-size-4xl` (12px to 36px)
- **Font Weights**: `--font-weight-normal` through `--font-weight-bold`
- **Line Heights**: `--line-height-tight`, `--line-height-normal`, `--line-height-relaxed`

### Spacing (8px Grid)

All spacing values are multiples of 8px:

- `--spacing-1`: 4px
- `--spacing-2`: 8px
- `--spacing-3`: 12px
- `--spacing-4`: 16px
- `--spacing-5`: 20px
- `--spacing-6`: 24px
- `--spacing-8`: 32px
- `--spacing-10`: 40px
- `--spacing-12`: 48px
- `--spacing-16`: 64px
- `--spacing-20`: 80px

### Border Radius

- `--radius-sm`: 6px
- `--radius-md`: 8px
- `--radius-lg`: 12px
- `--radius-xl`: 16px
- `--radius-2xl`: 24px
- `--radius-full`: 9999px

### Shadows

Four shadow levels for both light and dark themes:

- `--shadow-sm`: Subtle shadow
- `--shadow-md`: Medium shadow
- `--shadow-lg`: Large shadow
- `--shadow-xl`: Extra large shadow

### Transitions

- `--transition-fast`: 150ms
- `--transition-base`: 250ms
- `--transition-slow`: 350ms

All transitions use `cubic-bezier(0.4, 0, 0.2, 1)` easing for natural motion.

## Build Process

### Prerequisites

Node.js and npm must be installed.

### Installation

```bash
cd option_trading_system/web_layer
npm install
```

### Build Commands

**Development Build** (with source maps):
```bash
npm run build:css:dev
```

**Production Build** (compressed):
```bash
npm run build:css
```

**Watch Mode** (auto-compile on changes):
```bash
npm run watch:css
```

## Usage

### In HTML

Include the compiled CSS in your HTML:

```html
<link rel="stylesheet" href="/static/css/main.css">
```

### Theme Switching

Add the `data-theme` attribute to the `<html>` element:

```html
<!-- Light theme (default) -->
<html>

<!-- Dark theme -->
<html data-theme="dark">
```

### Using Design Tokens

Use CSS custom properties in your styles:

```css
.my-component {
  color: var(--color-text-primary);
  background-color: var(--color-surface);
  padding: var(--spacing-4);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-md);
  transition: all var(--transition-base) var(--ease-in-out);
}
```

### Utility Classes

The design system includes comprehensive utility classes:

**Colors:**
- `.text-primary`, `.text-success`, `.text-danger`, `.text-warning`, `.text-info`
- `.bg-primary`, `.bg-success`, `.bg-danger`, `.bg-warning`, `.bg-info`
- `.positive`, `.negative` (for financial values)

**Spacing:**
- Margin: `.m-{0-12}`, `.mt-{0-12}`, `.mb-{0-12}`, `.ml-{0-6}`, `.mr-{0-6}`, `.mx-{0-4}`, `.my-{0-6}`
- Padding: `.p-{0-12}`, `.pt-{0-8}`, `.pb-{0-8}`, `.pl-{0-6}`, `.pr-{0-6}`, `.px-{0-6}`, `.py-{0-6}`
- Gap: `.gap-{0-8}`

**Typography:**
- Font sizes: `.text-xs`, `.text-sm`, `.text-base`, `.text-lg`, `.text-xl`, `.text-2xl`, `.text-3xl`, `.text-4xl`
- Font weights: `.font-normal`, `.font-medium`, `.font-semibold`, `.font-bold`
- Text alignment: `.text-left`, `.text-center`, `.text-right`

**Layout:**
- Display: `.d-none`, `.d-block`, `.d-flex`, `.d-grid`
- Flexbox: `.flex-row`, `.flex-column`, `.justify-center`, `.align-center`
- Grid: `.grid-cols-{1-4}`

**Borders:**
- `.rounded-sm`, `.rounded`, `.rounded-md`, `.rounded-lg`, `.rounded-xl`, `.rounded-full`
- `.border`, `.border-t`, `.border-b`, `.border-l`, `.border-r`

**Shadows:**
- `.shadow-none`, `.shadow-sm`, `.shadow`, `.shadow-md`, `.shadow-lg`, `.shadow-xl`

**Animations:**
- `.animate-fade-in`, `.animate-slide-in-up`, `.animate-scale-in`
- `.animate-pulse`, `.animate-spin`, `.animate-bounce`
- `.hover-lift`, `.hover-scale`

## Accessibility

> Status as of 2026-12-17. The statements in this section describe historical design intent. No current WCAG 2.1 AA contrast measurement or browser acceptance artifact is recorded.

The design system was documented as targeting WCAG 2.1 AA standards. Current conformance has not been verified:

- All color combinations meet minimum contrast ratios (4.5:1 for normal text, 3:1 for large text)
- Respects `prefers-reduced-motion` media query
- Provides visible focus indicators for keyboard navigation
- Uses semantic HTML and proper ARIA labels

## Browser Support

- Chrome/Edge (latest 2 versions)
- Firefox (latest 2 versions)
- Safari (latest 2 versions)
- Mobile browsers (iOS Safari, Chrome Mobile)

## Maintenance

### Adding New Design Tokens

1. Add the token to `design-system/_variables.scss`
2. Export it as a CSS custom property in the appropriate file
3. Rebuild the CSS: `npm run build:css:dev`

### Modifying Existing Tokens

1. Update the value in `design-system/_variables.scss`
2. Rebuild the CSS: `npm run build:css:dev`
3. Test in both light and dark themes

### Creating New Utility Classes

Add utility classes to the appropriate design system file or `main.scss`, then rebuild.

## Performance

- Compiled CSS is minified for production
- Uses CSS custom properties for runtime theme switching (no JavaScript required)
- GPU-accelerated animations using `transform` and `opacity`
- Lazy-loaded non-critical styles

## Future Enhancements

- Component-specific SCSS files (cards, buttons, forms, etc.)
- Theme customization system
- Additional color schemes
- Advanced animation library
- CSS-in-JS integration (if needed)
