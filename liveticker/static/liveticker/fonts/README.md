# Bundled fonts

Open Sans (`OpenSans-Regular.ttf`, `OpenSans-SemiBold.ttf`,
`OpenSans-CondensedBold.ttf`) by the Open Sans Project Authors, licensed
under the **Apache License 2.0**.

- Source: <https://github.com/googlefonts/opensans>
- License: <https://www.apache.org/licenses/LICENSE-2.0>

They are bundled instead of read from the host so the result-card renderer
(`liveticker/service/result_card.py`) produces the same image in every
container image. They are server-side only: the PWA precache does not
include them.
