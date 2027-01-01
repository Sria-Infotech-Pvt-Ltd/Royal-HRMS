// @vitest-environment jsdom
// Gender and salutation in the hire wizard while the name is typed, chosen and changed again.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { useNameDefaults } from "@/hooks/useNameDefaults";
import GenderHint from "./GenderHint";

function Fields() {
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const defaults = useNameDefaults({ firstName, middleName: "", lastName });
  return (
    <>
      <input aria-label="first" value={firstName} onChange={event => setFirstName(event.target.value)} />
      <input aria-label="last" value={lastName} onChange={event => setLastName(event.target.value)} />
      <select aria-label="gender" value={defaults.gender} onChange={event => defaults.chooseGender(event.target.value)}>
        {["", "male", "female", "other"].map(value => <option key={value} value={value}>{value}</option>)}
      </select>
      <select aria-label="salutation" value={defaults.salutation} onChange={event => defaults.chooseSalutation(event.target.value)}>
        {["", "Mr.", "Ms.", "Mrs.", "Dr."].map(value => <option key={value} value={value}>{value}</option>)}
      </select>
      <GenderHint isFromName={defaults.isGenderFromName} isNameUnclear={defaults.isNameUnclear} />
    </>
  );
}

const enter = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const shown = () => [screen.getByLabelText<HTMLSelectElement>("gender").value, screen.getByLabelText<HTMLSelectElement>("salutation").value];
const FILLED = "Filled in from the name. Please check it.";
const UNCLEAR = "The name alone does not tell. Please choose.";
afterEach(cleanup);

describe("gender and salutation from the name", () => {
  it("fills them in, asks HR to check, and follows a corrected name", () => {
    render(<Fields />);
    enter("first", "Ravi");
    expect(shown()).toEqual(["male", "Mr."]);
    expect(screen.getByText(FILLED)).toBeTruthy();
    enter("first", "Priya");
    expect(shown()).toEqual(["female", "Ms."]);
  });

  it("never replaces what HR chose", () => {
    render(<Fields />);
    enter("first", "Ravi");
    enter("gender", "female");
    expect(shown()).toEqual(["female", "Ms."]);
    expect(screen.queryByText(FILLED)).toBeNull();
    enter("first", "Rahul");
    expect(shown()).toEqual(["female", "Ms."]);
  });

  it("leaves an unclear name empty and says so", () => {
    render(<Fields />);
    enter("first", "Kiran");
    enter("last", "Reddy");
    expect(shown()).toEqual(["", ""]);
    expect(screen.getByText(UNCLEAR)).toBeTruthy();
    enter("salutation", "Mrs.");
    expect(shown()).toEqual(["female", "Mrs."]);
    expect(screen.queryByText(UNCLEAR)).toBeNull();
  });
});
