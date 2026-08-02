import React from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity } from 'react-native';
import { colors, radius, spacing, TOUCH } from '../theme';

type Props = {
  options: string[];
  onPick: (value: string) => void;
};

export default function QuickReplies({ options, onPick }: Props) {
  if (options.length === 0) return null;
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.row}
      keyboardShouldPersistTaps="handled"
    >
      {options.map((option) => (
        <TouchableOpacity
          key={option}
          style={styles.chip}
          onPress={() => onPick(option)}
          accessibilityRole="button"
          accessibilityLabel={option}
        >
          <Text style={styles.chipText}>{option}</Text>
        </TouchableOpacity>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: {
    paddingHorizontal: spacing.lg,
    paddingBottom: spacing.sm,
    gap: spacing.sm,
    alignItems: 'flex-start',
  },
  chip: {
    minHeight: TOUCH - 8,
    justifyContent: 'center',
    paddingHorizontal: spacing.lg,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.teal,
    backgroundColor: colors.white,
  },
  chipText: {
    color: colors.teal,
    fontSize: 15,
    fontWeight: '600',
  },
});
