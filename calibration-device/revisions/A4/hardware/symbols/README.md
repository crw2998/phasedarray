# A4 resolved symbol libraries

These five libraries contain the resolved stock-symbol definitions used by the A4 schematic. The original namespaces and symbol names are retained. `../CalSource.kicad_sym` contains the eight custom definitions. Together they contain 22 definitions across six namespaces.

The generator resolves symbols from the KiCad distribution and applies its reviewed presentation. `generator/sync_symbol_libraries.py` stores that same presentation in project libraries, so native KiCad can compare the sheet caches against the definitions that actually produced them. No instance, UUID, pin or wire is changed by this synchronization.

`sym-lib-table` explicitly selects these local files. Replacing them with an arbitrary installed library revision can reintroduce mismatch warnings. After a deliberate symbol change, review its pins and regenerate the libraries; run the synchronization command with `--check` to verify equality without writing files. The generator's finishing step performs synchronization automatically.
