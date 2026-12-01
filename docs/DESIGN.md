# Querencia design adaptation

ArTs adapts design primitives from [Querencia](https://querencia.art/). The native Qt implementation is independent of the website.

| Querencia source | Qt adaptation |
| --- | --- |
| `src/library/tokens.css` and `src/styles/app.css` | Reused the dark canvas `#09090b`, section `#18181e`, card `#212129`, and popup `#2a2a34`. Reused primary `#f4f4f5`, secondary `#b0b0ba`, and tertiary `#96969f` text. Composited translucent control and border fills into solid tones for Qt. The light theme uses the light palette as its starting point. |
| `src/app/ui/Button.tsx` and `src/app/app-ui.css` | Qt buttons adapt primary, quiet, and ghost variants, compact and standard heights (28 and 32 px), 9 and 10 px radii, hover and press feedback, disabled styling, and a high-contrast focus outline. The primary action uses silver ink as its background. |
| `src/app/ui/SegmentedControl.tsx`, `src/app/app-ui.css`, and Orchard’s `SegmentedControl.svelte` | Exclusive Qt button group inside a pill track with 2 px inset and spacing. Applied the compact 28 px options and selected fill to preview backgrounds and theme. |
| Orchard `kit/src/components/ui/StatusDot.svelte`, `StatusBadge.svelte`, `status.ts`, and `kit/src/tokens.css` | Plain status with a visible label, 8 px dot, and 6 px gap. Used the dark green `#3aa460`, amber `#f2af48`, and red `#ee4848` solid tokens. In-progress jobs also report textual frame progress. |
| `src/library/ProductInteractions.tsx`, `src/library/product-interactions.css`, and Orchard’s `SettingsRail.svelte` | A native 8 px splitter with a marked grab area, mouse drag, width snaps, double-click collapse and restore, Home/End, and 12/24 px arrow-key steps. The rail uses muted links with a persistent selected state. Qt controls enforce the native layout’s minimum widths. |
| `src/app/ui/MultiSelect.tsx`, `DateRange.tsx`, `src/app/app-ui.css`, and Orchard’s `PopoverPanel.svelte` | Anchored Qt menu and combobox popups, dark raised fill, a clear selected row, keyboard navigation, Escape dismissal, and focus feedback. Qt paints and positions the popup. |

The gallery’s dotted split-panel workspace inspired the empty preview stage. The staged editor layout, canvas guides, restrained lavender for selected and interactive states, and cube-to-frames SVG icon belong to ArTs. The app uses system UI fonts and native controls, with no web assets, browser runtime, web blur, or spring-motion dependency.
