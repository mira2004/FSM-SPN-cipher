from math import floor as floor
from functools import lru_cache
from pathlib import Path
from numpy import array as array
from numpy import exp as exp
from numpy import zeros as zeros
from scipy.special import gammaincc as gammaincc
from scipy.special import hyp1f1 as hyp1f1


class TemplateMatching:
    @staticmethod
    def _default_template9_path() -> Path:
        return Path(__file__).resolve().parent / "data" / "template9.txt"

    @staticmethod
    @lru_cache(maxsize=8)
    def _load_template_patterns_cached(path_text: str, pattern_size: int) -> tuple[str, ...]:
        path = Path(path_text)
        tokens = [t.strip() for t in path.read_text(encoding="utf-8").split() if t.strip()]
        if not tokens:
            raise ValueError(f"Template file is empty: {path}")

        if all(len(t) == pattern_size and set(t) <= {"0", "1"} for t in tokens):
            return tuple(tokens)

        if all(t in {"0", "1"} for t in tokens):
            if len(tokens) % pattern_size != 0:
                raise ValueError(
                    f"Template bit stream length ({len(tokens)}) is not divisible by pattern size {pattern_size}."
                )
            patterns: list[str] = []
            for i in range(0, len(tokens), pattern_size):
                patterns.append("".join(tokens[i : i + pattern_size]))
            return tuple(patterns)

        raise ValueError(
            f"Unsupported template file format: {path}. "
            "Expected 9-bit patterns or whitespace-separated single bits."
        )

    @staticmethod
    def _split_blocks(binary_data: str, block: int) -> tuple[list[str], int]:
        block_size = floor(len(binary_data) / block)
        blocks = []
        for count in range(block):
            block_start = count * block_size
            block_end = block_start + block_size
            blocks.append(binary_data[block_start:block_end])
        return blocks, block_size

    @staticmethod
    def _non_overlapping_mean_variance(block_size: int, pattern_size: int) -> tuple[float, float]:
        mean = (block_size - pattern_size + 1) / pow(2, pattern_size)
        variance = block_size * (
            (1 / pow(2, pattern_size))
            - (((2 * pattern_size) - 1) / (pow(2, pattern_size * 2)))
        )
        return mean, variance

    @staticmethod
    def _count_non_overlapping_hits(block_data: str, template_pattern: str) -> int:
        hits = 0
        start = 0
        step = len(template_pattern)
        while True:
            pos = block_data.find(template_pattern, start)
            if pos < 0:
                break
            hits += 1
            start = pos + step
        return hits

    @staticmethod
    def load_template_patterns(
        template_file: str | None = None,
        *,
        pattern_size: int = 9,
    ) -> list[str]:
        """
        Load non-overlapping template patterns.
        Supports either:
          1) one 9-bit token per line, or
          2) NIST STS style file with whitespace-separated single bits.
        """
        path = Path(template_file) if template_file else TemplateMatching._default_template9_path()
        if not path.exists():
            raise FileNotFoundError(f"Template file not found: {path}")
        return list(
            TemplateMatching._load_template_patterns_cached(
                str(path.resolve()),
                pattern_size,
            )
        )

    @staticmethod
    def non_overlapping_test(binary_data:str, verbose=False, template_pattern='000000001', block=8):
        """
        Note that this description is taken from the NIST documentation [1]
        [1] http://csrc.nist.gov/publications/nistpubs/800-22-rev1a/SP800-22rev1a.pdf
        The focus of this test is the number of occurrences of pre-specified target strings. The purpose of this
        test is to detect generators that produce too many occurrences of a given non-periodic (aperiodic) pattern.
        For this test and for the Overlapping Template Matching test of Section 2.8, an m-bit window is used to
        search for a specific m-bit pattern. If the pattern is not found, the window slides one bit position. If the
        pattern is found, the window is reset to the bit after the found pattern, and the search resumes.
        :param      binary_data:        The seuqnce of bit being tested
        :param      template_pattern:   The pattern to match to
        :param      verbose             True to display the debug messgae, False to turn off debug message
        :param      block               The number of independent blocks. Has been fixed at 8 in the test code.
        :return:    (p_value, bool)     A tuple which contain the p_value and result of frequency_test(True or False)
        """

        pattern_size = len(template_pattern)
        blocks, block_size = TemplateMatching._split_blocks(binary_data, block)
        mean, variance = TemplateMatching._non_overlapping_mean_variance(block_size, pattern_size)
        pattern_counts = zeros(block)
        for count, block_data in enumerate(blocks):
            pattern_counts[count] = TemplateMatching._count_non_overlapping_hits(
                block_data,
                template_pattern,
            )

        # Calculate the xObs Squared statistic for these pattern matches
        xObs = 0
        for count in range(block):
            xObs += pow((pattern_counts[count] - mean), 2.0) / variance

        # Calculate and return the p value statistic
        p_value = gammaincc((block / 2), (xObs / 2))

        if verbose:
            print('Non-Overlapping Template Test DEBUG BEGIN:')
            print("\tLength of input:\t\t", len(binary_data))
            print('\tValue of Mean (µ):\t\t', mean)
            print('\tValue of Variance(σ):\t', variance)
            print('\tValue of W:\t\t\t\t', pattern_counts)
            print('\tValue of xObs:\t\t\t', xObs)
            print('\tP-Value:\t\t\t\t', p_value)
            print('DEBUG END.')

        return (p_value, (p_value >= 0.01))

    @staticmethod
    def non_overlapping_test_many(
        binary_data: str,
        *,
        template_patterns: list[str],
        block: int = 8,
        verbose: bool = False,
    ) -> list[tuple[str, float, bool]]:
        if not template_patterns:
            return []

        blocks, block_size = TemplateMatching._split_blocks(binary_data, block)
        pattern_size = len(template_patterns[0])
        mean, variance = TemplateMatching._non_overlapping_mean_variance(block_size, pattern_size)
        out: list[tuple[str, float, bool]] = []
        for pattern in template_patterns:
            pattern_counts = zeros(block)
            for count, block_data in enumerate(blocks):
                pattern_counts[count] = TemplateMatching._count_non_overlapping_hits(
                    block_data,
                    pattern,
                )

            xObs = 0.0
            for count in range(block):
                xObs += pow((pattern_counts[count] - mean), 2.0) / variance

            p_value = float(gammaincc((block / 2), (xObs / 2)))
            passed = bool(p_value >= 0.01)

            if verbose:
                print(f'Non-Overlapping Template Test DEBUG [{pattern}] BEGIN:')
                print("\tValue of Mean (µ):\t\t", mean)
                print('\tValue of Variance(σ):\t', variance)
                print('\tValue of W:\t\t\t\t', pattern_counts)
                print('\tValue of xObs:\t\t\t', xObs)
                print('\tP-Value:\t\t\t\t', p_value)
                print('DEBUG END.')
            out.append((pattern, float(p_value), bool(passed)))
        return out

    @staticmethod
    def non_overlapping_test_nist_148(
        binary_data: str,
        *,
        template_file: str | None = None,
        block: int = 8,
        verbose: bool = False,
    ) -> list[tuple[str, float, bool]]:
        patterns = TemplateMatching.load_template_patterns(
            template_file=template_file,
            pattern_size=9,
        )
        return TemplateMatching.non_overlapping_test_many(
            binary_data,
            template_patterns=patterns,
            block=block,
            verbose=verbose,
        )

    @staticmethod
    def overlapping_patterns(binary_data:str, verbose=False, pattern_size=9, block_size=1032):
        """
        Note that this description is taken from the NIST documentation [1]
        [1] http://csrc.nist.gov/publications/nistpubs/800-22-rev1a/SP800-22rev1a.pdf
        The focus of the Overlapping Template Matching test is the number of occurrences of pre-specified target
        strings. Both this test and the Non-overlapping Template Matching test of Section 2.7 use an m-bit
        window to search for a specific m-bit pattern. As with the test in Section 2.7, if the pattern is not found,
        the window slides one bit position. The difference between this test and the test in Section 2.7 is that
        when the pattern is found, the window slides only one bit before resuming the search.

        :param      binary_data:    a binary string
        :param      verbose         True to display the debug messgae, False to turn off debug message
        :param      pattern_size:   the length of the pattern
        :param      block_size:     the length of the block
        :return:    (p_value, bool) A tuple which contain the p_value and result of frequency_test(True or False)
        """
        length_of_binary_data = len(binary_data)
        pattern = ''
        for count in range(pattern_size):
            pattern += '1'

        number_of_block = floor(length_of_binary_data / block_size)

        # λ = (M-m+1)/pow(2, m)
        lambda_val = float(block_size - pattern_size + 1) / pow(2, pattern_size)
        # η = λ/2
        eta = lambda_val / 2.0

        pi = [TemplateMatching.get_prob(i, eta) for i in range(5)]
        diff = float(array(pi).sum())
        pi.append(1.0 - diff)

        pattern_counts = zeros(6)
        for i in range(number_of_block):
            block_start = i * block_size
            block_end = block_start + block_size
            block_data = binary_data[block_start:block_end]
            # Count the number of pattern hits
            pattern_count = 0
            j = 0
            while j < block_size:
                sub_block = block_data[j:j + pattern_size]
                if sub_block == pattern:
                    pattern_count += 1
                j += 1
            if pattern_count <= 4:
                pattern_counts[pattern_count] += 1
            else:
                pattern_counts[5] += 1

        xObs = 0.0
        for i in range(len(pattern_counts)):
            xObs += pow(pattern_counts[i] - number_of_block * pi[i], 2.0) / (number_of_block * pi[i])

        p_value = gammaincc(5.0 / 2.0, xObs / 2.0)

        if verbose:
            print('Overlapping Template Test DEBUG BEGIN:')
            print("\tLength of input:\t\t", length_of_binary_data)
            print('\tValue of Vs:\t\t\t', pattern_counts)
            print('\tValue of xObs:\t\t\t', xObs)
            print('\tP-Value:\t\t\t\t', p_value)
            print('DEBUG END.')


        return (p_value, (p_value >= 0.01))

    @staticmethod
    def get_prob(u, x):
        out = 1.0 * exp(-x)
        if u != 0:
            out = 1.0 * x * exp(2 * -x) * (2 ** -u) * hyp1f1(u + 1, 2, x)
        return out
