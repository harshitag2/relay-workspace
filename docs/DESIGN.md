# Relay 2: design references and decisions

Relay 3 retains these shared tokens and workspace patterns, and adds the Intelligence desk, workflow canvas, policy sandbox, task sequences, and a self-hosted API explorer. Its company research and public algorithm choices are documented in [BENCHMARK-AND-ALGORITHMS.md](BENCHMARK-AND-ALGORITHMS.md).

The interface was rebuilt as a daily work tool: an overview, record index, record drawer, pipeline, follow-up queue, reports, and an operations view. It uses neutral surfaces, a restrained orange accent, compact controls, and direct labels. There is no landing-page hero, decorative AI mascot, gradient backdrop, or invented growth metric.

## References researched

- [Twenty’s GitHub repository](https://github.com/twentyhq/twenty) and [product design document](https://github.com/twentyhq/twenty/blob/main/DESIGN.md): useful references for a quiet CRM workspace, semantic colour roles, record indexes, side panels, and consistent light/dark modes. Relay uses an independent implementation and palette.
- [Linear’s UI redesign article](https://linear.app/now/how-we-redesigned-the-linear-ui): informed the application frame, alignment between navigation and content, restrained chrome, and separation of important content from secondary controls.
- [cmdk](https://github.com/dip/cmdk): a reference for searchable commands, grouped results, and keyboard navigation. Relay implements its own small vanilla-JavaScript menu, without importing React or cmdk source.
- [Huly’s repository](https://github.com/hcengineering/platform): reviewed as a broader workspace reference. Relay keeps its scope focused on enquiry intake and review rather than reproducing a general collaboration suite.

No source, logos, screenshots, or commercial product assets from those projects are bundled in Relay. References guided interaction patterns, not a pixel-for-pixel clone.

## Decisions visible in the build

The dashboard is an operational view. The volume chart uses actual creation timestamps, including zero-volume days; the budget total is explicitly indicated interest. The inbox is built around record scanning, filtering, selection, and reversible changes. A record opens on the right, retaining the list as context. Selecting an evidence quote highlights the exact source passage.

Owner, due date, next step, and tags are explicit properties with a save action. Reply editing remains separate from internal notes. Unsaved reply edits survive property changes within the current page session, while approval only applies to saved wording. An activity timeline makes mutations inspectable.

The command menu supports Ctrl/Cmd+K, arrow keys, Enter, and Escape. Small screens retain named navigation controls and move properties below the source detail. Both colour themes use shared surface, border, text, and state tokens. Reduced-motion preferences disable transitions.

The reliability view treats evaluation as a product feature: a fixed local dataset, per-case outcomes, and visible known gaps. A small honest benchmark is preferable to an unexplained confidence percentage.
