#include "tactical_rng.h"
#include <cassert>
#include <thread>

int main() {
    using namespace spellcross_tactical::rng;
    // MSVC CRT reference sequence for seed 1, independent of the gameplay fixture.
    SeedLegacy(1);
    for (int expected : {41, 18467, 6334, 26500, 19169, 15724, 11478, 29358})
        assert(LegacyDraw() == expected);
    std::thread worker([] { assert(LegacyDraw() == 41); });
    worker.join();
    assert(LegacyDraw() == 26962);
    SeedLegacy(1);
    {
        ScopedSeed reaction(197);
        Roll(100);
        assert(LegacyDraw() == 41);
    }
    assert(LegacyDraw() == 18467);
}
