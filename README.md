# CivicConnect

A resident spots a pothole near a bus stop. They pin the location, describe the damage and get a ticket. The roads team can use that same ticket to assign a repair, share a photo and ask the resident to confirm the fix.

CivicConnect is a student project for a simulated municipality. No reports go to a real council or emergency service.

![Design preview of the same streetlight repair in the municipal queue and on a phone](docs/screens.svg)

## Try the design

Open [docs/wireframe.html](docs/wireframe.html) from a local copy in any modern browser. From GitHub, download the file first. Edit the sample report, review it and follow the ticket. Change the window width to try the phone layout. Reload to reset the demo.

**Progress** · Day 1 of the [15-day roadmap](ROADMAP.md) is complete. The demo keeps its data in the page. Day 2 adds the Django server and database connection.

## Design notes

| Question | Guide |
| --- | --- |
| Who can see or change a report? | [Requirements and roles](docs/requirements.md) |
| What happens after someone submits it? | [Workflows and screens](docs/user-workflows.md) |
| Where does the Python code belong? | [Architecture](docs/architecture.md) |
| What do we store and how do the records connect? | [Database design](docs/database-design.md) |
| How will the website and mobile app talk to the server? | [REST API](docs/api-design.md) |

The responsive website and installable web app will share one Django backend. PostgreSQL with PostGIS will handle location queries. Category suggestions and duplicate detection come later. A resident must always be able to submit a report without a model, a camera or GPS permission.
