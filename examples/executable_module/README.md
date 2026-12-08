# External executable module example

1. Set `NRV_TRUSTED_MODULES_ROOT` to a separate operator-managed directory outside NRV storage. After reviewing the code, copy this folder there as `my-physics-calculator`. Legacy browser ZIP uploads are disabled.
2. Put the trusted executable in that folder as `calculator.exe`.
3. The executable receives two command-line arguments: the absolute path to `input.json` and the absolute path where it must write `output.json`.
4. Open **Modules** in NRV and press **Refresh**.

The runner invokes the executable without a shell, creates a separate run directory, limits execution time, captures stdout/stderr and reads only the declared output. It is a bounded interface for trusted scientific programs, not a hardened malware sandbox and not network isolation.
