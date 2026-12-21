from pathlib import Path
import segment,time
if __name__=='__main__':
    for i in range(1,7):
        task=Path('results/grid_study')/('CASE_%02d'%i)
        end=time.time()+600
        while not (task/'grid.json').is_file():
            if time.time()>end:raise TimeoutError(task.name)
            time.sleep(1)
        segment.infer([task])
