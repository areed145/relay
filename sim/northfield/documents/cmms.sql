-- The field's maintenance system, made up. Whoever runs the exercise makes a SQLite file from it.
CREATE TABLE work_orders (
  number INTEGER PRIMARY KEY, equipment TEXT, title TEXT, status TEXT, priority INTEGER, raised TEXT, finished TEXT, found TEXT
);
INSERT INTO work_orders VALUES
  (40112, 'SWD-P', 'Strainer blocked, pump tripped', 'closed', 1, '2026-09-14', '2026-09-14', 'Scale and sand. Strainer cleaned, basket worn'),
  (40155, 'SWD-P', 'Replace strainer basket', 'closed', 2, '2026-09-16', '2026-09-30', 'New basket, 3 mm mesh'),
  (40207, 'NCS-B', 'High vibration at full load', 'closed', 2, '2026-10-08', '2026-10-11', 'Coupling realigned'),
  (40261, 'W-104', 'Heat trace dead on flowline', 'closed', 2, '2026-10-29', '2026-11-05', 'Breaker replaced'),
  (40288, 'W-106', 'Heat trace check before winter', 'open', 3, '2026-11-02', NULL, NULL),
  (40303, 'TWR-S', 'Battery low at the south tower', 'open', 2, '2026-11-20', NULL, 'New batteries ordered, due in January'),
  (40319, 'DISPOSAL PUMP', 'Seal weeping, watch it', 'open', 3, '2026-12-03', NULL, 'About 5 drops a minute'),
  (40322, 'PUMP HOUSE', 'Door does not close', 'open', 4, '2026-12-05', NULL, NULL);
CREATE TABLE equipment (
  tag TEXT PRIMARY KEY, what TEXT, maker TEXT, model TEXT, serial TEXT, motor_power TEXT, installed TEXT, cost_center TEXT
);
INSERT INTO equipment VALUES
  ('SWD-P', 'Disposal pump', 'Brazos Pump Works', 'TX-900', 'BPW-88-0141', '250 hp', '2021-05-11', '4410'),
  ('NCS-A', 'Lift gas compressor', 'Llano Compression', 'LC-3400', 'LC34-2207', '1340 hp', '2019-02-20', '4420'),
  ('NCS-B', 'Lift gas compressor', 'Llano Compression', 'LC-3400', 'LC34-2208', '1340 hp', '2019-02-20', '4420'),
  ('TWR-S', 'Radio tower', 'Caprock Tower', '80 ft guyed', 'CT-5519', NULL, '2018-08-02', '4470'),
  ('PUMP HOUSE', 'Building', NULL, NULL, NULL, NULL, '2017-01-15', '4410');
