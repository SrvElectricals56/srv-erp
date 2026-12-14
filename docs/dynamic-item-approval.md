# Approval-gated dynamic Item variants

Dynamic Item Approval resolves existing Item variants and creates missing variants only when users need them. Missing variants remain disabled until another authorized user approves them, preventing uncontrolled Item-master proliferation.

The complete final-user documentation is organized by task:

- [Dynamic Item Approval user guide](dynamic-item/README.md)
- [Getting started](dynamic-item/getting-started.md)
- [Requester guide](dynamic-item/requester-guide.md)
- [Approver guide](dynamic-item/approver-guide.md)
- [Masters administrator guide](dynamic-item/administrator-guide.md)
- [Statuses and business rules](dynamic-item/statuses-and-rules.md)
- [Troubleshooting](dynamic-item/troubleshooting.md)

Start with [Getting started](dynamic-item/getting-started.md) for a complete first request and approval walkthrough.

### Administrator item and brand corrections

For SRV orders, the primary **Submit** button saves the latest edits and executes
the workflow Submit action, moving the order from Pending draft to Approved
submitted. Other brands retain the review handoff and Administrator approval.
Background autosave always saves drafts and never submits an order.

Administrator can edit draft order items and Brand / Marka in the normal Sales
Order form before approval. Approval submits the order. On submitted orders,
Administrator can use **Edit Order** to edit Brand / Marka and the existing
items table inline on the Sales Order page. No dialog opens. **Save Changes**
saves the edits; **Cancel** reloads the saved order without writing.
The toolbar and keyboard Save actions use the same correction service. It saves
brand and item changes together and retains the submitted approval state.
Save, Update and reload actions show a Loading… overlay until the work finishes;
the overlay also clears if an action fails.
All remaining rows must match the selected brand (items without a Brand variant
attribute remain allowed). A stale order must be reloaded before saving.

To grant this access, open a **Role Profile**, tick **edit approved order** in
its Roles list and save. Users assigned that profile receive **Edit Order** on
approved Sales Orders after refreshing their session. This permission is synced
to profile users immediately on save, including revocation, without waiting for
the standard Role Profile background job. Profiles containing this role (or
removing it) apply their changes
synchronously, so saving them does not create a queued document lock. Other
profiles retain standard Frappe behavior. Administrator retains
access. The role is created during installation and migration; it is not
automatically assigned to any User or Role Profile. It grants Sales Order read,
write and create permissions (ERPNext requires create to add or replace item
rows), and is the workflow's edit role for Approved orders. Approval and
cancellation actions retain their configured approver role.

The endpoint checks this role on the server. ERPNext still
validates quantities, rates, credit limits, reservations and linked transactions.
Replacing an item creates a fresh row; delivered, billed, reserved or otherwise
committed rows remain subject to ERPNext's removal checks. Cancelled orders cannot
be edited. A successful correction adds an order timeline comment.
