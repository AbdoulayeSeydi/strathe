DDS messages made by other programs, for `test_dds_proofs.py` (PROJECT_STATUS.md #102).

- `cyclonedds_11_1_1_types.json.gz`: 160 random types with random values, encoded by CycloneDDS 11.1.1 in XCDR1 and XCDR2
  (`stress/dds_cyclone_102.py types OUT.json 160 7`).
- `fastdds_3_6_3_types.json.gz`: 160 random types, and every tenth of the types in github.com/eProsima/dds-types-test with
  its IDL text, filled with random values and encoded by eProsima's Fast DDS 3.6.3 in XCDR1 and XCDR2
  (`stress/dds_fastdds_102.py sample OUT.json.gz`). The IDL is Copyright Proyectos y Sistemas de Mantenimiento SL
  (eProsima), Apache License 2.0.
- `ros2_talker.mcap`, `one_writer_change_partition.mcap`: unchanged, from github.com/eProsima/DDS-Record-Replay
  (`ddsreplayer/test/resources/recordings`), Copyright Proyectos y Sistemas de Mantenimiento SL (eProsima), Apache License
  2.0 (https://www.apache.org/licenses/LICENSE-2.0). Made by eProsima's DDS Recorder.
