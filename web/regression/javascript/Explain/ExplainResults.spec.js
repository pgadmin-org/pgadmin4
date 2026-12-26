/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { fireEvent, render, screen } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import Explain from 'sources/Explain';

jest.mock('sources/api_instance', ()=>()=>({get:()=>Promise.resolve({data:{}})}));
jest.mock('sources/url_for', ()=>()=>'/mock');
jest.mock('sources/Explain/Graphical', ()=>function Graphical({planData}) { return <div>{planData.Plan['Node Type']}</div>; });
jest.mock('sources/Explain/Analysis', ()=>()=>null);
jest.mock('sources/Explain/ExplainStatistics', ()=>()=>null);
jest.mock('sources/Explain/AIInsights', ()=>function AIInsights({sql}) { return <div>{sql}</div>; });

const ThemedExplain = withTheme(Explain);
const plan = name=>[{Plan:{'Node Type':name}}];
const select = {statement_index:0,status:'ok',command_tag:'SELECT',sql:'SELECT 1',plan:plan('Result')};
const update = {statement_index:1,status:'ok',command_tag:'UPDATE',sql:'UPDATE t SET n=1',plan:plan('ModifyTable')};
const ddl = {statement_index:2,status:'skipped',command_tag:'CREATE TABLE',sql:'CREATE TABLE t(n int)',message:'No plan for DDL'};

describe('Explain statement selection', ()=>{
  it('preserves the legacy plans API', ()=>{
    render(<ThemedExplain plans={select.plan} />);
    expect(screen.getByText('Result')).toBeVisible();
    expect(screen.queryByRole('tablist',{name:'Explain statements'})).toBeNull();
  });

  it('omits the outer bar for one successful plan', ()=>{
    render(<ThemedExplain explainResults={[select]}/>);
    expect(screen.getAllByRole('tablist')).toHaveLength(1);
    expect(screen.getByText('Result')).toBeVisible();
  });

  it('switches the graph and SQL together and clears the plan on skipped SQL', ()=>{
    render(<ThemedExplain explainResults={[select,update,ddl]} llmEnabled />);
    expect(screen.getByRole('tablist',{name:'Explain statements'})).toBeVisible();
    expect(screen.getByText('Result')).toBeVisible();
    fireEvent.click(screen.getByRole('tab',{name:/2 · UPDATE/}));
    expect(screen.getByText('ModifyTable')).toBeVisible();
    fireEvent.click(screen.getByRole('tab',{name:'AI Insights'}));
    expect(screen.getByText(update.sql)).toBeVisible();
    fireEvent.click(screen.getByRole('tab',{name:/CREATE TABLE/}));
    expect(screen.getByText(ddl.sql)).toBeVisible();
    expect(screen.getByText(ddl.message)).toBeVisible();
    expect(screen.queryByText('ModifyTable')).toBeNull();
    expect(screen.queryByText(update.sql)).toBeNull();
    fireEvent.click(screen.getByRole('tab',{name:/1 · SELECT/}));
    expect(screen.getByText('Result')).toBeVisible();
  });

  it('distinguishes an executed command from a skipped statement', ()=>{
    const executed = {...ddl,status:'not_explainable',message:'Statement executed',rows_affected:1};
    render(<ThemedExplain explainResults={[{...update,command_tag:'EXPLAIN'},executed]}/>);
    expect(screen.getByRole('tab',{name:'1 · UPDATE'})).toBeVisible();
    fireEvent.click(screen.getByRole('tab',{name:'2 · CREATE TABLE (no plan)'}));
    expect(screen.getByText('Rows affected: 1')).toBeVisible();
    expect(screen.queryByText('Skipped')).toBeNull();
  });

  it('shows a command written over several lines with single spaces', ()=>{
    render(<ThemedExplain explainResults={[select,{...ddl,command_tag:null,sql:'create \n\t table t AS SELECT 1'}]}/>);
    expect(screen.getByRole('tab',{name:'2 · CREATE TABLE (skipped)'}).textContent).toBe('2 · CREATE TABLE (skipped)');
  });

  it.each(['skipped','not_explainable'])('renders %s SQL as plain text', status=>{
    const sql = 'CREATE TABLE "<b>table</b>" (id INT)';
    const {container} = render(<ThemedExplain explainResults={[{...ddl,status,sql}]} />);
    expect(screen.getByText(sql)).toBeVisible();
    expect(screen.getByText(status==='skipped' ? 'Skipped' : 'Not explainable')).toBeVisible();
    expect(container.querySelector('b')).toBeNull();
    expect(screen.queryByText('Graphical')).toBeNull();
  });
});
