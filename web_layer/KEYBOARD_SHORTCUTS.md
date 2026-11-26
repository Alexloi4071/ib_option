# Keyboard Shortcuts and Navigation Guide

## Overview

The Options Analysis System WebUI supports comprehensive keyboard navigation and shortcuts to enhance accessibility and productivity.

## Global Keyboard Shortcuts

### Theme and Settings
- **Alt + T**: Toggle between light and dark theme
- **Alt + S**: Focus on the ticker input field (quick search)

### Actions
- **Alt + R**: Run analysis (submit form)
- **Alt + C**: Clear form
- **Alt + D**: Download results
- **Alt + 1-9**: Jump to module section (e.g., Alt+1 for Module 1)

### Navigation
- **Tab**: Move forward through interactive elements
- **Shift + Tab**: Move backward through interactive elements
- **Home**: Scroll to top of page
- **End**: Scroll to bottom of page
- **Escape**: Close open modals or dialogs
- **?**: Show keyboard shortcuts help overlay

### Form Controls
- **Enter**: Submit the analysis form (when focused on form elements)
- **Space**: Toggle checkboxes and switches

## Table Navigation

When focused on a table cell, you can use arrow keys to navigate:

- **Arrow Left**: Move to the previous cell in the row
- **Arrow Right**: Move to the next cell in the row
- **Arrow Up**: Move to the cell above in the same column
- **Arrow Down**: Move to the cell below in the same column

## Focus Management

### Skip to Content
- A "Skip to content" link appears at the top of the page when using keyboard navigation
- Press **Tab** from the top of the page to access it
- Press **Enter** to skip directly to the main content area

### Focus Indicators
All interactive elements display a visible focus indicator when navigated to via keyboard:
- Blue outline (2px solid)
- Subtle shadow for enhanced visibility
- Consistent across all themes

## Modal and Dialog Navigation

When a modal or dialog is open:
- Focus is automatically trapped within the modal
- **Tab** cycles through focusable elements within the modal
- **Shift + Tab** cycles backward
- **Escape** closes the modal

## Form Navigation

### Input Fields
- **Tab**: Move to next field
- **Shift + Tab**: Move to previous field
- **Arrow Up/Down**: Navigate select dropdown options
- **Space**: Open select dropdown
- **Enter**: Submit form (when on submit button)

### Checkboxes and Switches
- **Space**: Toggle checkbox/switch state
- **Enter**: Activate (same as Space)

## Accessibility Features

### Screen Reader Support
- All interactive elements have appropriate ARIA labels
- Live regions announce dynamic content changes
- Progress updates are announced during analysis
- Error messages are announced with role="alert"

### High Contrast Mode
- Focus indicators are enhanced in high contrast mode
- Outline width increases to 3px
- All interactive elements remain clearly visible

### Reduced Motion
- Animations are disabled or simplified when `prefers-reduced-motion` is enabled
- Focus transitions remain instant
- All functionality works without animations

## Best Practices for Keyboard Users

1. **Use Tab to explore**: Press Tab repeatedly to discover all interactive elements
2. **Look for focus indicators**: The blue outline shows where you are
3. **Use shortcuts**: Memorize Alt+T and Alt+S for quick access
4. **Navigate tables efficiently**: Use arrow keys instead of Tab in tables
5. **Close modals quickly**: Press Escape to close any open dialog

## Customization

Keyboard shortcuts are managed by the `AccessibilityManager` class. To customize:

1. Open `static/js/accessibility-manager.js`
2. Locate the `setupKeyboardShortcuts()` method
3. Add or modify keyboard event listeners
4. Update this documentation with any changes

## Browser Compatibility

Keyboard navigation is supported in:
- Chrome/Edge (latest 2 versions)
- Firefox (latest 2 versions)
- Safari (latest 2 versions)
- Mobile browsers (with external keyboard)

## Troubleshooting

### Focus indicator not visible
- Check if browser has custom focus styles
- Verify CSS is loaded correctly
- Try refreshing the page

### Keyboard shortcuts not working
- Ensure no browser extension is intercepting keys
- Check if focus is in an input field (shortcuts may be disabled)
- Verify JavaScript is enabled

### Tab order seems wrong
- This may indicate a bug - please report it
- Check if tabindex attributes are set correctly
- Verify DOM order matches visual order

## Reporting Issues

If you encounter any keyboard navigation or accessibility issues, please report them with:
- Browser and version
- Operating system
- Steps to reproduce
- Expected vs actual behavior

## Future Enhancements

Planned keyboard navigation improvements:
- Customizable keyboard shortcuts
- More granular table navigation
- Command palette (Ctrl+K) - placeholder implemented
