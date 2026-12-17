# Keyboard Shortcuts Quick Reference

> Status as of 2026-12-17. This is a historical Web UI reference. Keyboard and assistive-technology behavior has not been validated on the current repository, and this page is not evidence of WCAG conformance.

## 🎯 Most Used Shortcuts

| Shortcut | Action |
|----------|--------|
| `?` | Show this help |
| `Alt` + `T` | Toggle theme |
| `Alt` + `S` | Focus search |
| `Alt` + `R` | Run analysis |
| `Esc` | Close dialogs |

## 📋 All Shortcuts

### Navigation
| Shortcut | Action |
|----------|--------|
| `Tab` | Next element |
| `Shift` + `Tab` | Previous element |
| `Home` | Scroll to top |
| `End` | Scroll to bottom |
| `Esc` | Close modal/dialog |

### Actions
| Shortcut | Action |
|----------|--------|
| `Alt` + `T` | Toggle light/dark theme |
| `Alt` + `S` | Focus ticker input |
| `Alt` + `R` | Run analysis |
| `Alt` + `C` | Clear form |
| `Alt` + `D` | Download results |
| `Alt` + `1-9` | Jump to module (1-9) |

### Table Navigation
| Shortcut | Action |
|----------|--------|
| `←` `→` `↑` `↓` | Navigate cells |

### Help
| Shortcut | Action |
|----------|--------|
| `?` | Show keyboard shortcuts |

## 💡 Tips

- Press `?` anytime to see the full help overlay
- Shortcuts are disabled when typing in input fields
- All actions provide screen reader announcements
- Works on mobile with external keyboard

## 🎨 Visual Guide

```
┌─────────────────────────────────────────┐
│  Press ? to show keyboard shortcuts     │
│                                         │
│  Navigation          Actions            │
│  ───────────        ────────            │
│  Tab                Alt + T             │
│  Shift + Tab        Alt + S             │
│  Home               Alt + R             │
│  End                Alt + C             │
│  Esc                Alt + D             │
│                     Alt + 1-9           │
│                                         │
│  Table Navigation   Help                │
│  ─────────────      ────                │
│  ← → ↑ ↓            ?                   │
└─────────────────────────────────────────┘
```

## 🔧 Customization

To customize keyboard shortcuts, edit:
```
static/js/accessibility-manager.js
```

Look for the `setupKeyboardShortcuts()` method.

## 📱 Mobile Support

Keyboard shortcuts work on mobile devices when using an external keyboard. Touch gestures remain the primary input method for mobile users.

## ♿ Accessibility

All keyboard shortcuts:
- ✅ Work with screen readers
- ✅ Provide visual feedback
- ✅ Announce actions to assistive technology
- WCAG 2.1 AA alignment was a design target. Current conformance is unverified.
- ✅ Support high contrast mode
- ✅ Respect reduced motion preferences

---

**Need help?** Press `?` to see the interactive help overlay!
