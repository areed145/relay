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
