from math import isnan as isnan
from numpy import abs as abs
from numpy import append as append
from numpy import array as array
from numpy import bincount as bincount
from numpy import clip as clip
from numpy import concatenate as concatenate
from numpy import cumsum as cumsum
from numpy import frombuffer as frombuffer
from numpy import ones as ones
from numpy import sqrt as sqrt
from numpy import sum as sum
from numpy import transpose as transpose
from numpy import unique as unique
from numpy import where as where
from numpy import zeros as zeros
from scipy.special import erfc as erfc
from scipy.special import gammaincc as gammaincc

class RandomExcursions:

    @staticmethod
    def _binary_to_pm_one(binary_data: str):
        ascii_bits = frombuffer(binary_data.encode("ascii"), dtype="uint8").astype("int16")
        return (2 * (ascii_bits - 48)) - 1

    @staticmethod
    def random_excursions_test(binary_data:str, verbose=False, state=1):
        """
        from the NIST documentation http://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-22r1a.pdf

        The focus of this test is the total number of times that a particular state is visited (i.e., occurs) in a
        cumulative sum random walk. The purpose of this test is to detect deviations from the expected number
        of visits to various states in the random walk. This test is actually a series of eighteen tests (and
        conclusions), one test and conclusion for each of the states: -9, -8, …, -1 and +1, +2, …, +9.

        :param      binary_data:    a binary string
        :param      verbose         True to display the debug messgae, False to turn off debug message
        :return:    (p_value, bool) A tuple which contain the p_value and result of frequency_test(True or False)
        """

        length_of_binary_data = len(binary_data)
        # Form the normalized (-1, +1) sequence X in which the zeros and ones of the input sequence (ε)
        # are converted to values of –1 and +1 via X = X1, X2, … , Xn, where Xi = 2εi – 1.
        sequence_x = RandomExcursions._binary_to_pm_one(binary_data)

        # Compute partial sums Si of successively larger subsequences, each starting with x1. Form the set S
        cumulative_sum = cumsum(sequence_x)

        # Form a new sequence S' by attaching zeros before and after the set S. That is, S' = 0, s1, s2, … , sn, 0.
        # If the walk already ends at zero (s_n = 0), a second zero is not appended: otherwise an empty "cycle" appears between s_n and
        # the appended zero and J is overestimated by 1 (in NIST STS 2.1.2 the last cycle
        # is counted only when s_n != 0).
        if cumulative_sum[-1] == 0:
            cumulative_sum = concatenate((array([0]), cumulative_sum))
        else:
            cumulative_sum = concatenate((array([0]), cumulative_sum, array([0])))

        # These are the states we are going to look at
        x_values = array([-4, -3, -2, -1, 1, 2, 3, 4])
        index = x_values.tolist().index(state)

        # Identify all the locations where the cumulative sum revisits 0
        position = where(cumulative_sum == 0)[0]
        num_cycles = len(position) - 1
        cycle_boundaries = position[1:]

        state_count = zeros((len(x_values), num_cycles), dtype="int16")
        for idx_state, state_value in enumerate(x_values):
            state_positions = where(cumulative_sum == state_value)[0]
            if len(state_positions) == 0:
                continue
            cycle_ids = cycle_boundaries.searchsorted(state_positions, side="left")
            state_count[idx_state] = clip(
                bincount(cycle_ids, minlength=num_cycles),
                0,
                5,
            )

        su = zeros((len(x_values), 6), dtype="int32")
        for cycle in range(6):
            su[:, cycle] = (state_count == cycle).sum(axis=1)

        pi = ([([RandomExcursions.get_pi_value(uu, state) for uu in range(6)]) for state in x_values])
        inner_term = num_cycles * array(pi)
        xObs = sum(1.0 * (array(su) - inner_term) ** 2 / inner_term, axis=1)
        p_values = ([gammaincc(2.5, cs / 2.0) for cs in xObs])

        if verbose:
            print('Random Excursion Test DEBUG BEGIN:')
            print("\tLength of input:\t", length_of_binary_data)
            count = 0
            print('\t\t STATE \t\t\t xObs \t\t\t\t\t\t p_value  \t\t\t\t\t Result')
            for item in p_values:
                print('\t\t', repr(x_values[count]).rjust(2), ' \t\t ', xObs[count],' \t\t ', repr(item).rjust(21), ' \t\t\t ', (item >= 0.01))
                count += 1
            print('DEBUG END.')

        states = ['-4', '-3', '-2', '-1', '+1', '+2', '+3', '+4',]
        result = []
        count = 0
        for item in p_values:
            result.append((states[count], x_values[count], xObs[count], item, (item >= 0.01)))
            count += 1

        return result

    @staticmethod
    def variant_test(binary_data:str, verbose=False):
        """
        from the NIST documentation http://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-22r1a.pdf

        :param binary_data:
        :param verbose:
        :return:
        """
        length_of_binary_data = len(binary_data)
        sum_int = RandomExcursions._binary_to_pm_one(binary_data)
        cumulative_sum = cumsum(sum_int)

        values, counts = unique(cumulative_sum, return_counts=True)
        mask = abs(values) <= 9
        values = values[mask]
        counts = counts[mask]
        order = values.argsort()
        values = values[order]
        counts = counts[order]

        frequency_by_state = {int(v): int(c) for v, c in zip(values.tolist(), counts.tolist())}
        # J is the number of cycles: the zeros of the partial sum plus the final cycle if the walk does not end at zero
        j = frequency_by_state.get(0, 0) + (1 if cumulative_sum[-1] != 0 else 0)

        p_values = []
        li_data = []
        index = []
        for value in values.tolist():
            ivalue = int(value)
            if ivalue == 0:
                continue
            count = frequency_by_state[ivalue]
            fvalue = float(ivalue)
            index.append(fvalue)
            li_data.append([fvalue, count])
            den = sqrt(2 * j * (4 * abs(fvalue) - 2))
            p_values.append(erfc(abs(count - j) / den))

        if verbose:
            print('Random Excursion Variant Test DEBUG BEGIN:')
            print("\tLength of input:\t", length_of_binary_data)
            print('\tValue of j:\t\t', j)
            print('\tP-Values:')
            print('\t\t STATE \t\t COUNTS \t\t P-Value \t\t Conclusion')
            count = 0
            for item in p_values:
                print('\t\t', repr(li_data[count][0]).rjust(4), '\t\t', li_data[count][1], '\t\t', repr(item).ljust(14), '\t\t', (item >= 0.01))
                count += 1
            print('DEBUG END.')


        states = []
        for item in index:
            if item < 0:
                states.append(str(item))
            else:
                states.append('+' + str(item))

        result = []
        count = 0
        for item in p_values:
            result.append((states[count], li_data[count][0], li_data[count][1], item, (item >= 0.01)))
            count += 1

        return result

    @staticmethod
    def get_pi_value(k, x):
        """
        This method is used by the random_excursions method to get expected probabilities
        """
        if k == 0:
            out = 1 - 1.0 / (2 * abs(x))
        elif k >= 5:
            out = (1.0 / (2 * abs(x))) * (1 - 1.0 / (2 * abs(x))) ** 4
        else:
            out = (1.0 / (4 * x * x)) * (1 - 1.0 / (2 * abs(x))) ** (k - 1)
        return out

    @staticmethod
    def get_frequency(list_data, trigger):
        """
        This method is used by the random_excursions_variant method to get frequencies
        """
        frequency = 0
        for (x, y) in list_data:
            if x == trigger:
                frequency = y
        return frequency
