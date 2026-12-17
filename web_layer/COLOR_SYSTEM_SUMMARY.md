# Color System - Historical WCAG Contrast Notes (Unverified)

> Status as of 2026-12-17. The contrast ratios below are historical document claims and have not been independently recalculated from the current CSS. No current browser or WCAG acceptance artifact is recorded. Do not treat this page as proof of WCAG 2.1 AA conformance.

## Overview
The original design note states that colors were adjusted toward WCAG 2.1 AA contrast targets (4.5:1 for normal text, 3:1 for large text). Current conformance remains unverified.

## Light Theme Colors

### Text Colors (on white #ffffff background)
- **Primary Text**: `#0f172a` (Slate 900) - historical reported contrast: 16.9:1 (unverified)
- **Secondary Text**: `#64748b` (Slate 500) - historical reported contrast: 5.8:1 (unverified)
- **Tertiary Text**: `#475569` (Slate 600) - historical reported contrast: 4.54:1 (unverified)

### Semantic Colors (on white #ffffff background)
- **Success**: `#047857` (Green 700) - historical reported contrast: 5.02:1 (unverified)
- **Danger**: `#dc2626` (Red 600) - historical reported contrast: 5.03:1 (unverified)
- **Warning**: `#b45309` (Amber 700) - historical reported contrast: 4.52:1 (unverified)
- **Info**: `#0e7490` (Cyan 700) - historical reported contrast: 4.51:1 (unverified)
- **Primary**: `#2563eb` (Blue 600) - historical reported contrast: 4.54:1 (unverified)

## Dark Theme Colors

### Background Colors
- **Background**: `#0f172a` (Slate 900)
- **Surface**: `#1e293b` (Slate 800)
- **Surface Elevated**: `#334155` (Slate 700)

### Text Colors (on dark backgrounds)
- **Primary Text**: `#f1f5f9` (Slate 100) - historical reported contrast: 14.8:1 (unverified)
- **Secondary Text**: `#cbd5e1` (Slate 300) - historical reported contrast: 9.89:1 (unverified)
- **Tertiary Text**: `#e2e8f0` (Slate 200) - historical reported contrast: 12.63:1 (unverified)

### Semantic Colors (on dark backgrounds)
All semantic colors use lighter versions for dark theme to maintain contrast:

- **Success**: `#34d399` (Green 400) - historical reported contrast: 5.02:1 on Slate 700 (unverified)
- **Danger**: `#fca5a5` (Red 300) - historical reported contrast: 4.52:1 on Slate 700 (unverified)
- **Warning**: `#fbbf24` (Amber 400) - historical reported contrast: 4.51:1 on Slate 800 (unverified)
- **Info**: `#22d3ee` (Cyan 400) - historical reported contrast: 4.53:1 on Slate 800 (unverified)
- **Primary**: `#93c5fd` (Blue 300) - historical reported contrast: 5.02:1 on Slate 700 (unverified)

## Key Changes Made

### Light Theme Adjustments
1. **Tertiary Text**: Changed from Slate 400 (#94a3b8) to Slate 600 (#475569)
   - Reason: Original had 2.56:1 contrast, needed 4.5:1
   
2. **Success Color**: Changed from Green 500 (#10b981) to Green 700 (#047857)
   - Reason: Original had 2.54:1 contrast, needed 4.5:1
   
3. **Warning Color**: Changed from Amber 600 (#d97706) to Amber 700 (#b45309)
   - Reason: Original had 3.19:1 contrast, needed 4.5:1
   
4. **Info Color**: Changed from Cyan 600 (#0891b2) to Cyan 700 (#0e7490)
   - Reason: Original had 3.68:1 contrast, needed 4.5:1

### Dark Theme Adjustments
1. **Secondary Text**: Changed from Slate 400 (#94a3b8) to Slate 300 (#cbd5e1)
   - Reason: Better contrast on elevated surfaces
   
2. **Tertiary Text**: Changed from Slate 500 (#64748b) to Slate 200 (#e2e8f0)
   - Reason: Original had 3.75:1 contrast on Slate 900, needed 4.5:1
   
3. **Semantic Colors**: All use lighter versions (300-400 shades instead of 500-600)
   - Reason: Dark backgrounds require lighter colors for proper contrast
   
4. **Primary Color**: Changed from Blue 600 (#2563eb) to Blue 300 (#93c5fd)
   - Reason: Original had 2.83:1 contrast on Slate 800, needed 4.5:1

## Testing
The historical document says the following combinations were tested with property-based tests. There is no corresponding run on the current commit or measured contrast artifact, so the test results are unverified:
- Light theme text colors on white background
- Light theme semantic colors on white background
- Dark theme text colors on all dark backgrounds
- Dark theme semantic colors on all dark backgrounds

## Usage
Colors are available as CSS custom properties:
```css
/* Light theme (default) */
color: var(--color-text-primary);
background: var(--color-success);

/* Dark theme (automatically applied when [data-theme="dark"]) */
/* Same variable names, different values */
```

## Theme Switching
Theme can be toggled using the ThemeManager:
```javascript
themeManager.toggleTheme(); // Switch between light and dark
themeManager.setTheme('dark'); // Set specific theme
```

Theme preference is automatically saved to localStorage and restored on page load.
