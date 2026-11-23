# ETH free rooms

Finds ETH Zurich rooms with no booking in a day and time window, using ETH's public room info API.

```bash
python3 eth_rooms.py fetch --days 14
python3 eth_rooms.py free --day today --start 16:00 --end 18:00 --campus H
python3 eth_rooms.py free --day wed --start 10:00 --end 12:00 --building HCI HIL --min-seats 20
python3 eth_rooms.py page   # writes free_rooms.html, an offline filter page
```

Endpoints: `https://ethz.ch/bin/ethz/roominfo?path=/rooms` and
`...?path=/rooms/<BLDG FLOOR ROOM>/allocations&from=YYYY-MM-DD&to=YYYY-MM-DD`.
Free means nothing is booked in ETH's schedule. Night blocks mark building closing.
