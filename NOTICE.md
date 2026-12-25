# Distribution notices

Clefcore source code and the bundled command guide are distributed under
the MIT licence in LICENSE. The core wheel uses the Python standard library.
It contains no optional dependency code, external score collections or fonts.

The following are separately installed components. These observations refer
to the versions reviewed for the alpha. Consult the licence files of the exact
distributions you install, including any bundled native libraries and data.

<div align="center">

| Extra | Component | Licence |
|:---|:---|:---|
| import | music21 10.5.3 | BSD-3-Clause |
| render | Verovio 6.5.0 | LGPL-3.0-only |
| render | resvg-py 0.5.0 | MIT |
| render | Pillow 13.0.0 | MIT-CMU |
| align | NumPy 2.5.5 | BSD-3-Clause, 0BSD, MIT, Zlib and CC0-1.0 |
| match | Partitura 1.9.1 | Apache-2.0 |
| test | pytest 9.2.0 | MIT |

</div>

Optical recognition requires a separate installation of Audiveris.
Its executable and models are outside the Clefcore distribution.
