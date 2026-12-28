-- The airport's facilities system, made up. Whoever runs the exercise makes a SQLite file from it.
CREATE TABLE inspections (id TEXT PRIMARY KEY, asset TEXT, inspected TEXT, by_whom TEXT, result TEXT, due TEXT);
INSERT INTO inspections VALUES
  ('I-2201', 'GS-28R', '2026-11-03', 'nav shop', 'Pass. Path angle 3.01 degrees', '2027-02-03'),
  ('I-2202', 'LOC-28R', '2026-11-03', 'nav shop', 'Pass', '2027-02-03'),
  ('I-2209', 'BAG-1', '2026-11-17', 'belt crew', 'Belt 3 tracks to the left. Adjusted, look again in a month', '2026-12-17'),
  ('I-2214', 'PWR-A', '2026-11-24', 'electricians', 'Standby started in 9 s. Battery at end of life', '2027-05-24'),
  ('I-2215', 'PWR-B', '2026-11-24', 'electricians', 'Standby started in 8 s', '2027-05-24'),
  ('I-2230', 'CCR28L', '2026-12-09', 'electricians', 'Current 0.1 A low at step 5, within limits', '2027-06-09'),
  ('I-2231', 'DEICE TANK', '2026-12-10', 'ramp', 'Fluid at 62 %, strength in range', '2027-01-10');
CREATE TABLE assets (asset TEXT PRIMARY KEY, what TEXT, maker TEXT, model TEXT, serial TEXT, rating TEXT, in_service TEXT, room TEXT);
INSERT INTO assets VALUES
  ('PWR-A', 'Switchgear and standby', 'Bayline Switchgear', 'BX-15', 'BX-70331', '15 kV, 1200 A', '2014-06-01', 'E-101'),
  ('PWR-B', 'Switchgear and standby', 'Bayline Switchgear', 'BX-15', 'BX-70332', '15 kV, 1200 A', '2014-06-01', 'E-102'),
  ('BAG-1', 'Bag line', 'Tidewater Conveyor', 'TC-24', 'TC24-118', '1800 bags/h', '2016-03-14', 'B-010'),
  ('CCR28L', 'Edge lights regulator', 'Lumen Field Systems', 'CR-30', 'CR30-4406', '30 kW', '2020-10-05', 'V-2'),
  ('GS-28R', 'Glide slope', 'Fairwind Navaids', 'GS-2', 'GS2-0093', NULL, '2012-09-19', 'N-1');
