# From a report to a repair

A resident reports a pothole by the bus stand. An administrator checks the location and routes the ticket to Roads. An officer assigns a worker. After the repair, the resident can compare the original and repair photos and say whether the road is usable again.

## Who uses each screen

```mermaid
flowchart TD
    Citizen["Citizen"] --> Form["Report and track a problem"]
    Citizen --> Confirm["Confirm a repair or ask for another visit"]
    Admin["Municipal administrator"] --> Triage["Review and route a ticket"]
    Officer["Department officer"] --> Assign["Assign a worker"]
    Admin --> Assign
    Officer --> Work["Record progress and evidence"]
    Worker["Field worker"] --> Work
    Owner["Super admin"] --> Setup["Manage accounts, departments and rules"]
```

## Ticket lifecycle

```mermaid
stateDiagram-v2
    [*] --> Submitted
    Submitted --> UnderReview
    UnderReview --> Rejected
    UnderReview --> Duplicate
    UnderReview --> Verified
    Verified --> Assigned
    Assigned --> InProgress
    InProgress --> Resolved
    Resolved --> Closed
    Resolved --> UnderReview : Reopen
    Closed --> UnderReview : Reopen
    Rejected --> [*]
    Duplicate --> [*]
```

The status codes below are the values used in the [API](api-design.md). Reopening is an event that returns the report to review. It preserves the old timeline.

| From | To | Who and what is required |
| --- | --- | --- |
| New report | `submitted` | Citizen confirms the preview. The server records a ticket and first event together. |
| `submitted` | `under_review` | Administrator starts review. A department may be suggested or selected before verification. |
| `under_review` | `verified` | Administrator or officer of the receiving department confirms the problem. |
| `under_review` | `rejected` | Administrator gives the resident a reason. |
| `under_review` | `duplicate` | Administrator links an open original. Keep the new ticket and show only safe progress from the original. |
| `verified` | `assigned` | Administrator or receiving officer selects an active worker in the chosen department. |
| `assigned` | `in_progress` | Assigned worker, department officer or administrator records that work has started. |
| `in_progress` | `resolved` | Assigned worker, department officer or administrator supplies a repair note and after photo. |
| `resolved` | `closed` | Reporter confirms the fix, or an administrator follows the configured closure policy. Automatic closure is off by default. |
| `resolved` | `under_review` | Reporter or administrator disputes the fix with a reason. End the old assignment and keep its evidence. |
| `closed` | `under_review` | Reporter or administrator gives a reason to reopen. Keep all previous closure and repair events. |

Changing a route, reassigning an active job or flagging an overdue report records an audit event and leaves the status unchanged. A replaced worker loses access immediately. The [reminder command](local-setup.md#8-try-the-staff-queue) flags overdue work for the assigned worker and department officers. If the assignment is missing or inactive, municipal administrators see the reminder.

The reporter can [confirm a fix and rate it](api-design.md#repairs-and-feedback) once per ticket. If the problem returns, reopening keeps the old photos, notes and any feedback. Only the reporter can close a repair by default.

## Screen layouts

The [desktop and phone layouts](screens.svg) show how a repair appears to both teams and residents. Open the [interactive wireframe](wireframe.html) locally. Try editing the sample, reviewing it and submitting a demo ticket. Open **My reports** to compare it with an older repair. The map is illustrative and the page never sends the form.

| Screen | Desktop | Phone |
| --- | --- | --- |
| Report | Details and a location panel side by side | Single column with the same fields and map |
| Review | Read-only details with the selected location | Stacked summary, edit and submit actions |
| My reports | Ticket, location and latest status in each row | Compact rows with wrapping text and a status label |
| Tracking | Ticket summary next to dated progress | Summary above the timeline |
| [Staff queue](local-setup.md#8-try-the-staff-queue) | Filters, ticket list and the selected job side by side | Expandable filters followed by tickets and the selected job |

## Check the wireframe

1. Replace the title with spaces. Review should stay on the form until you enter a title.
2. Select Town park gate and check that the pin moves. Review and edit the report. The new location should still be selected.
3. Submit the demo report twice in quick succession. My reports should have just one new ticket alongside the sample streetlight job.
4. Open the older ticket. It should show five events ending at In progress. Reload and check that only the original sample remains.
5. Repeat at phone width. The location panel should move below the form fields. Both screens should work without horizontal scrolling.

## Try these cases during implementation

1. Deny GPS permission. Choose a location manually. Submit once, disconnect before the receipt arrives and retry. Expect the same ticket.
2. As a second resident, report the same pothole. Link it during review. Keep both records and hide the other person's details.
3. Move a repair to a different worker while the original worker has the page open. An attempted update from the old page must fail.
4. Try closing a ticket as the worker. Then upload evidence, resolve it and let the resident reopen it. The first repair should still appear in history.
5. Turn off the classifier and map provider. Manual category and coordinate entry should still work.
