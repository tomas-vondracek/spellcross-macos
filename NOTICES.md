# Attribution and source

Spellcross Reloaded by Luboš Horák; foundations by Stanislav Mašláň.

Copyright (c) 2026 Luboš Horák

https://github.com/luboshorak/spellcross-reloaded

Original Spellcross Map Editor portions: Copyright (c) 2021-2025 Stanislav Maslan (MIT).

The Windows reference workflow adapts the [upstream build](https://github.com/luboshorak/spellcross-reloaded/blob/e97755288d40e976cbfd3beb3eef41ae4a576e25/.github/workflows/windows-game-build.yml) for manual builds, diagnostics and source packaging. By default it compiles the unmodified upstream game. The optional `campaign` build applies the native patch and links the diagnostic console, including the Windows-only graphical call guards. Its source archive includes the modified project and driver. Each artifact includes the corresponding engine source, dependency notices and rebuild instructions. [CPAL-1.0](https://github.com/luboshorak/spellcross-reloaded/blob/e97755288d40e976cbfd3beb3eef41ae4a576e25/LICENSE) applies to designated restoration contributions; inherited and third-party code retain [their respective terms](https://github.com/luboshorak/spellcross-reloaded/tree/e97755288d40e976cbfd3beb3eef41ae4a576e25/docs/legal). This is an independent project. No rights to original commercial assets or trademarks are granted.

## Native archive and tactical replay patch

`native/reloaded-macos.patch` derives from [Spellcross Reloaded by Initial Developer Luboš Horák](https://github.com/luboshorak/spellcross-reloaded/tree/e97755288d40e976cbfd3beb3eef41ae4a576e25). The patch includes a dated change entry in `docs/legal/CHANGES.md`. Changes to Covered Code are under [CPAL-1.0](native/licenses/CPAL-1.0.txt). Retain the original headers, [Map Editor MIT notice](native/licenses/MIT-Maslan.txt) and [legacy MIT notice](native/licenses/MIT-legacy.txt). See [WORKSPACE.md](WORKSPACE.md#native-component-checks) for source and build instructions. The replay target also links wxWidgets and libpng and compiles upstream third-party code, including RtAudio, cxxmidi, stb_vorbis and libsmacker. Keep the upstream dependency notices, licenses, corresponding source and any required relinking materials with any binary distribution. No native binary is included here.

## MIT excerpts

The following terms apply to the cxxmidi header excerpts in `native/reloaded-macos.patch` (Copyright (c) 2018 Stan Chlebicki) and the [Spellcross Asset Converter](https://github.com/luboshorak/spellcross-asset-converter/tree/25f6861b6ea31b7b6ef32868616c55d0ccbbc010) excerpts in `ffmpeg9.patch` (Copyright (c) 2026 Lubos Horak).

MIT License

Copyright (c) 2018 Stan Chlebicki

Copyright (c) 2026 Lubos Horak

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
