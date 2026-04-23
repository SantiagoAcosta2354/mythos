test("ambiguous requests use deep reasoning", () => {
  expect(route(ambiguousRequest)).toBe("deep_reasoning");
});

